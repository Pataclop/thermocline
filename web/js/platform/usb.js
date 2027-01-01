// Reglage des puces USB-serie par WebUSB, pour les navigateurs sans Web Serial.
//
// Les suites de commandes viennent des pilotes publics: ch341.c, cp210x.c et
// ftdi_sio.c de Linux, et usb-serial-for-android. Toutes reglent la meme chose:
// 115200 bauds, 8 bits, parite paire, 1 stop, DTR et RTS relaches.

const CH340 = 0x1a86;
const CP210X = 0x10c4;
const FTDI = 0x0403;

export const USB_FILTERS = [
  [CH340, 0x7523], [CH340, 0x7522], [CH340, 0x5523],
  [CP210X, 0xea60], [CP210X, 0xea70],
  [FTDI, 0x6001], [FTDI, 0x6010], [FTDI, 0x6011], [FTDI, 0x6014], [FTDI, 0x6015],
].map(([vendorId, productId]) => ({ vendorId, productId }));

class Driver {
  constructor(device, face) {
    this.device = device;
    this.face = face;
  }

  async send(recipient, request, value, index, data) {
    const setup = { requestType: "vendor", recipient, request, value, index };
    const { status } = await (data
      ? this.device.controlTransferOut(setup, data)
      : this.device.controlTransferOut(setup));
    if (status !== "ok") throw new Error(`USB 0x${request.toString(16)}: ${status}`);
  }

  async purge() {}
  async release() {}

  /** Octets utiles d'un paquet recu. */
  payload(packet) {
    return packet.slice();
  }
}

class Ch340 extends Driver {
  write(request, value, index) {
    return this.send("device", request, value, index);
  }

  async ask(request, value) {
    const { status, data } = await this.device.controlTransferIn(
      { requestType: "vendor", recipient: "device", request, value, index: 0 }, 2);
    if (status !== "ok" || data.byteLength < 2) throw new Error("CH340");
  }

  /** Diviseur de ch341.c pour 115200 bauds; le bit 7 envoie chaque octet sans attendre. */
  async speed() {
    await this.write(0x9a, 0x1312, 0xcc83);
    await this.write(0x9a, 0x0f2c, 0x0008);
  }

  async setup() {
    await this.ask(0x5f, 0); // version de la puce
    await this.write(0xa1, 0, 0); // mise en route
    await this.speed();
    await this.ask(0x95, 0x2518);
    await this.write(0x9a, 0x2518, 0x00db); // emission, reception, parite paire, 8 bits
    await this.ask(0x95, 0x0706);
    await this.write(0xa1, 0x501f, 0xd90a);
    await this.speed();
    await this.write(0x9a, 0x2518, 0x00db);
    await this.write(0xa4, 0xffff, 0); // DTR et RTS relaches (bits inverses)
    await this.write(0x9a, 0x2727, 0); // pas de controle de flux
  }
}

class Cp210x extends Driver {
  write(request, value, data) {
    return this.send("interface", request, value, this.face, data);
  }

  async setup() {
    await this.write(0x00, 0x0001); // mise en route
    await this.write(0x07, 0x0300); // DTR et RTS relaches
    await this.write(0x13, 0, new Uint8Array(16)); // pas de controle de flux
    await this.write(0x1e, 0, new Uint8Array([0x00, 0xc2, 0x01, 0x00])); // 115200
    await this.write(0x03, 0x0820); // 8 bits, parite paire, 1 stop
  }

  purge() {
    return this.write(0x12, 0x000f);
  }

  release() {
    return this.write(0x00, 0x0000);
  }
}

class Ftdi extends Driver {
  write(request, value, index = this.face + 1) {
    return this.send("device", request, value, index);
  }

  async setup() {
    const { device } = this;
    // Les puces a plusieurs ports, et les modeles H, veulent le numero du port.
    const named = [7, 8, 9].includes(device.deviceVersionMajor)
      || device.configuration.interfaces.length > 1;
    await this.write(0x00, 0); // remise a zero
    await this.write(0x01, 0x0300); // DTR et RTS relaches
    await this.write(0x02, 0); // pas de controle de flux
    await this.write(0x03, 26, named ? this.face + 1 : 0); // 3 MHz / 26 = 115385
    await this.write(0x04, 0x0208); // 8 bits, parite paire, 1 stop
    await this.write(0x09, 4); // rend les octets recus au bout de 4 ms, pas 16
  }

  async purge() {
    await this.write(0x00, 1);
    await this.write(0x00, 2);
  }

  /** Chaque paquet commence par deux octets d'etat. */
  payload(packet) {
    return packet.slice(2);
  }
}

export function driverFor(device, face) {
  const Kind = { [CH340]: Ch340, [CP210X]: Cp210x, [FTDI]: Ftdi }[device.vendorId];
  return new Kind(device, face);
}
