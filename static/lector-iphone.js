// Lector de códigos de barras para navegadores sin lector propio (iPhone).
// Usa la cámara en alta resolución y se maneja igual que Html5Qrcode: start, stop y clear.
BarcodeDetectionAPI.prepareZXingModule({
  overrides: { locateFile: (archivo) => "/static/" + archivo },
  fireImmediately: true
});

class LectorIphone {
  constructor(id) { this.caja = document.getElementById(id); }

  async start(_camara, _opciones, alLeer) {
    const detector = new BarcodeDetectionAPI.BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a", "upc_e"] });
    this.flujo = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } }
    });

    // Con zoom 2x se sostiene el celular más lejos y la cámara sí enfoca
    const pista = this.flujo.getVideoTracks()[0];
    const puede = pista.getCapabilities ? pista.getCapabilities() : {};
    if (puede.zoom && puede.zoom.max >= 2) {
      await pista.applyConstraints({ advanced: [{ zoom: 2 }] }).catch(() => {});
    }

    const marco = document.createElement("div");
    marco.className = "marco";
    const video = document.createElement("video");
    video.muted = true;
    video.setAttribute("playsinline", "");  // sin esto el iPhone lo abre en pantalla completa
    video.srcObject = this.flujo;
    marco.append(video, document.createElement("span"));
    this.caja.append(marco);
    await video.play();

    const lienzo = document.createElement("canvas");
    this.activo = true;
    const mirar = async () => {
      if (!this.activo) return;
      try {
        const ancho = video.videoWidth, alto = video.videoHeight;
        if (ancho) {
          // Solo se lee la franja central de lo que se ve en pantalla
          const escala = Math.max(marco.clientWidth / ancho, marco.clientHeight / alto);
          const w = Math.floor(marco.clientWidth / escala * 0.9);
          const h = Math.floor(marco.clientHeight / escala * 0.45);
          lienzo.width = w;
          lienzo.height = h;
          lienzo.getContext("2d").drawImage(video, (ancho - w) / 2, (alto - h) / 2, w, h, 0, 0, w, h);
          const hallados = await detector.detect(lienzo);
          if (this.activo && hallados.length) await alLeer(hallados[0].rawValue);
        }
      } catch (e) {
        console.error(e);  // un cuadro fallido no detiene la cámara
      }
      if (this.activo) setTimeout(mirar, 100);
    };
    mirar();
  }

  async stop() {
    this.activo = false;
    if (this.flujo) this.flujo.getTracks().forEach((p) => p.stop());
  }

  clear() { this.caja.innerHTML = ""; }
}
