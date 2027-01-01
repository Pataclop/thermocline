// Applique le dernier theme connu avant le premier affichage, sans eclair blanc.
try {
  if (localStorage.getItem("thermocline:theme") === "light") {
    document.documentElement.dataset.theme = "light";
    document.querySelector('meta[name="theme-color"]').content = "#f5f7fa";
  }
} catch {
  // Stockage interdit: le theme sombre convient.
}
