// L'application Android execute le carnet; la page lui parle par un pont.

const native = window.ThermoclineAndroid;
const waiting = new Map();
let next = 1;
let onProgress = null;

window.thermoclineReply = (id, json) => {
  const reply = waiting.get(Number(id));
  waiting.delete(Number(id));
  reply?.(json);
};
window.thermoclineProgress = (text) => onProgress?.(text);
window.thermoclineCable = (present) =>
  window.dispatchEvent(new CustomEvent("thermocline:cable", { detail: present === true }));

function ask(send) {
  return new Promise((resolve, reject) => {
    const id = next++;
    waiting.set(id, (json) => {
      try {
        const reply = typeof json === "string" ? JSON.parse(json) : json;
        if ("error" in reply) reject(new Error(reply.error));
        else resolve(reply.ok);
      } catch (error) {
        reject(error);
      }
    });
    try {
      send(id);
    } catch (error) {
      waiting.delete(id);
      reject(error);
    }
  });
}

export default {
  name: "android",
  start: async () => {},
  call: (name, params = {}) => ask((id) => native.call(id, name, JSON.stringify(params))),
  needsInstall: () => false,
  cableProblem: () => "",
  cableMethods: () => ["android"],
  async readComputer(full, progress) {
    onProgress = progress;
    try {
      return await ask((id) => native.readComputer(id, full));
    } finally {
      onProgress = null;
    }
  },
  cancelRead: null,
  isVolatile: () => false,
  getSecret: async (name) => native.getSecret(name) || "",
  setSecret: async (name, value) => native.setSecret(name, value),
};
