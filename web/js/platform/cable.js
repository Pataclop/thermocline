// Le cable dans un navigateur: Web Serial d'abord, WebUSB a defaut.
//
// Une liaison (`Link`) a les methodes open, close, purge, write et read, qui
// rendent des promesses; `py/browser.py` les attend pour le carnet.
// Reglages: 115200 bauds, 8 bits, parite paire, 1 stop, DTR et RTS relaches.

import { t } from "../i18n.js";
import { USB_FILTERS, driverFor } from "./usb.js";

const WRITE_TIMEOUT = 5000;

/** Octets recus en attente, et le lecteur qui les attend. */
class Inbox {
  #chunks = [];
  #wake = null;
  #error = null;

  push(bytes) {
    if (!bytes.length) return;
    this.#chunks.push(bytes);
    this.#wake?.();
  }

  fail(error) {
    this.#error ??= error;
    this.#wake?.();
  }

  clear() {
    this.#chunks = [];
  }

  /** Au plus `size` octets; un tableau vide si rien n'arrive a temps. */
  async read(size, timeout) {
    if (!this.#chunks.length && !this.#error) {
      await new Promise((resolve) => {
        const timer = setTimeout(resolve, timeout);
        this.#wake = () => {
          clearTimeout(timer);
          resolve();
        };
      });
      this.#wake = null;
    }
    if (this.#error) throw this.#error;
    const first = this.#chunks[0];
    if (!first) return new Uint8Array();
    if (first.length <= size) return this.#chunks.shift();
    this.#chunks[0] = first.subarray(size);
    return first.slice(0, size);
  }
}

function within(promise, delay) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(t("cable_lost"))), delay);
  });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
}

class Link {
  inbox = new Inbox();
  opened = false;

  read(size, timeout) {
    return this.inbox.read(size, timeout);
  }

  /** Interrompt la lecture en cours; le carnet referme ensuite la liaison. */
  cancel() {
    this.inbox.fail(new Error(t("cancelled")));
  }
}

class SerialLink extends Link {
  constructor(port) {
    super();
    this.port = port;
  }

  async open() {
    if (this.opened) return;
    try {
      await this.port.open({
        baudRate: 115200, dataBits: 8, parity: "even", stopBits: 1,
        flowControl: "none", bufferSize: 16384,
      });
    } catch (error) {
      throw new Error(t("cable_busy"), { cause: error });
    }
    this.opened = true;
    // Certains pilotes refusent de toucher a ces lignes: ce n'est pas bloquant.
    await this.port.setSignals({ dataTerminalReady: false, requestToSend: false })
      .catch((error) => console.warn("DTR/RTS", error));
    this.pumping = this.#pump();
  }

  async #pump() {
    while (this.opened && this.port.readable) {
      this.reader = this.port.readable.getReader();
      try {
        for (;;) {
          const { value, done } = await this.reader.read();
          if (done) break;
          this.inbox.push(value);
        }
      } catch (error) {
        // Parite ou tampon plein: le flux repart, le protocole redemandera.
        console.warn("Web Serial", error);
      } finally {
        this.reader.releaseLock();
      }
    }
    if (this.opened) this.inbox.fail(new Error(t("cable_lost")));
  }

  async write(bytes) {
    if (!this.port.writable) throw new Error(t("cable_lost"));
    const writer = this.port.writable.getWriter();
    try {
      await within(writer.write(bytes), WRITE_TIMEOUT);
    } finally {
      writer.releaseLock();
    }
  }

  async purge() {
    this.inbox.clear();
  }

  async close() {
    if (!this.opened) return;
    this.opened = false;
    await this.reader?.cancel().catch(() => {});
    await this.pumping;
    await this.port.close();
  }
}

/** Demandes de lecture en vol: la puce a un tout petit tampon a vider vite. */
const TRANSFERS = 8;

class UsbLink extends Link {
  constructor(device) {
    super();
    this.device = device;
  }

  async open() {
    if (this.opened) return;
    const { device } = this;
    try {
      await device.open();
      if (!device.configuration) await device.selectConfiguration(1);
      const isBulk = (way) => (point) => point.type === "bulk" && point.direction === way;
      const face = device.configuration.interfaces.find(({ alternate }) =>
        alternate.endpoints.some(isBulk("in")) && alternate.endpoints.some(isBulk("out")));
      await device.claimInterface(face.interfaceNumber);
      this.input = face.alternate.endpoints.find(isBulk("in"));
      this.output = face.alternate.endpoints.find(isBulk("out"));
      this.driver = driverFor(device, face.interfaceNumber);
      await this.driver.setup();
    } catch (error) {
      await device.close().catch(() => {});
      throw new Error(t("cable_busy"), { cause: error });
    }
    this.opened = true;
    this.pumping = this.#pump();
  }

  async #pump() {
    // Un seul paquet par demande: une demande plus longue attendrait un paquet
    // court, qui ne vient pas quand la reponse remplit exactement les paquets.
    const ask = () => {
      const transfer = this.device.transferIn(this.input.endpointNumber, this.input.packetSize);
      transfer.catch(() => {});
      return transfer;
    };
    const flying = Array.from({ length: TRANSFERS }, ask);
    try {
      while (this.opened) {
        const { data, status } = await flying.shift();
        if (status === "stall") await this.device.clearHalt("in", this.input.endpointNumber);
        if (data?.byteLength) {
          this.inbox.push(this.driver.payload(
            new Uint8Array(data.buffer, data.byteOffset, data.byteLength)));
        }
        flying.push(ask());
      }
    } catch (error) {
      if (this.opened) this.inbox.fail(new Error(t("cable_lost"), { cause: error }));
    }
  }

  async write(bytes) {
    const sent = await within(
      this.device.transferOut(this.output.endpointNumber, bytes), WRITE_TIMEOUT);
    if (sent.status !== "ok" || sent.bytesWritten !== bytes.length) {
      throw new Error(t("cable_lost"));
    }
  }

  async purge() {
    await this.driver.purge();
    this.inbox.clear();
  }

  async close() {
    if (!this.opened) return;
    this.opened = false;
    await this.driver.release().catch(() => {});
    await this.device.close();
    await this.pumping;
  }
}

/**
 * Moyens offerts par ce navigateur, le meilleur d'abord. Chrome pour Android
 * annonce Web Serial sans toujours y montrer les cables: WebUSB y passe devant.
 */
export function cableMethods() {
  const found = [];
  if ("serial" in navigator) found.push("serial");
  if ("usb" in navigator) found.push("usb");
  return /Android/.test(navigator.userAgent) ? found.reverse() : found;
}

/** Fait choisir le cable; rien si la boite du navigateur est refermee. */
export async function chooseCable(method = cableMethods()[0]) {
  try {
    return method === "usb"
      ? new UsbLink(await navigator.usb.requestDevice({ filters: USB_FILTERS }))
      : new SerialLink(await navigator.serial.requestPort());
  } catch (error) {
    if (error.name === "NotFoundError") return null;
    throw error;
  }
}
