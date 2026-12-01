// Stile delle pagine: Tailwind 3.4.17 (la stessa versione del vecchio runtime nel browser), compilato una volta
// in gdm/static/css/tailwind.css con compila_stile.bat. Contiene solo le classi usate nei template: dopo aver
// aggiunto una classe nuova a un template va ricompilato (il test "Stile compilato" lo controlla).
module.exports = {
  content: {
    relative: true,  // percorsi relativi a questo file, non alla cartella da cui si lancia il comando
    files: ["../../gdm/templates/**/*.html", "../../gdm/static/js/**/*.js"],
  },
  theme: { extend: {} },
  plugins: [],
};
