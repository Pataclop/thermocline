// Les donnees du navigateur: une seule fiche IndexedDB qui contient tout le
// dossier du carnet. Elle est remplacee d'un bloc: jamais de moitie d'ecriture.

const DATABASE = "thermocline";
const STORE = "carnet";
const KEY = "fichiers";

function open() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function transact(mode, action) {
  const database = await open();
  try {
    return await new Promise((resolve, reject) => {
      const transaction = database.transaction(STORE, mode, { durability: "strict" });
      const request = action(transaction.objectStore(STORE));
      transaction.oncomplete = () => resolve(request.result);
      transaction.onabort = transaction.onerror = () => reject(transaction.error);
    });
  } finally {
    database.close();
  }
}

/** Rend `{chemin: Uint8Array}`, ou rien au premier demarrage. */
export const loadFiles = () => transact("readonly", (store) => store.get(KEY));

export const saveFiles = (files) => transact("readwrite", (store) => store.put(files, KEY));
