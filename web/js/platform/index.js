// Choisit qui execute le carnet: l'application Android, ou la page elle-meme.

const source = window.ThermoclineAndroid ? "./android.js" : "./browser.js";

export const platform = (await import(source)).default;
