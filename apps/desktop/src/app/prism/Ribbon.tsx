import { useEffect, useRef } from "react";
// Canvas equations from the supplied Prism Studio HTML.
export function Ribbon() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!ref.current?.getContext) return;
    const ribbon = ref.current;
    if (!window.CanvasRenderingContext2D) return;
    const ctx = ribbon.getContext("2d")!;
    if (!ctx) return;
    let dx = 0,
      dy = 0,
      tx = 0,
      ty = 0,
      burst = 0,
      last = 0,
      clock = 0,
      frame = 0;
    const move = (e: PointerEvent) => {
      tx = e.clientX / innerWidth - 0.5;
      ty = e.clientY / innerHeight - 0.5;
    };
    const pulse = () => {
      burst = 1;
    };
    const tick = (t: number) => {
      if (
        document.documentElement.dataset.motion !== "reduce" &&
        t - last >= 33
      ) {
        clock += Math.min(0.07, (t - last) / 1000);
        last = t;
        dx += (tx - dx) * 0.09;
        dy += (ty - dy) * 0.09;
        burst *= 0.9;
        drawRibbon(clock);
      }
      frame = requestAnimationFrame(tick);
    };
    function drawRibbon(t: number) {
      const host = ribbon.parentElement;
      if (!host) return;
      if (ribbon.parentNode !== host) host.prepend(ribbon);
      let w = host.clientWidth,
        h = host.clientHeight,
        d = Math.min(devicePixelRatio, 1.5);
      if (!w || !h) return;
      if (
        ribbon.width !== Math.round(w * d) ||
        ribbon.height !== Math.round(h * d)
      ) {
        ribbon.width = Math.round(w * d);
        ribbon.height = Math.round(h * d);
      }
      ctx.setTransform(d, 0, 0, d, 0, 0);
      ctx.clearRect(0, 0, w, h);
      const { sin, cos, PI } = Math,
        cx = w * (0.65 + 0.032 * sin(t * 0.46) + dx * 0.085),
        cy = h * (0.5 + 0.055 * cos(t * 0.52) + dy * 0.18),
        R = Math.min(w * 0.19, h * 0.67);
      ctx.globalCompositeOperation = "lighter";
      const halo = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * 1.8);
      halo.addColorStop(0, "#8754ff54");
      halo.addColorStop(0.62, "#6a30ee20");
      halo.addColorStop(1, "#4562ff00");
      ctx.fillStyle = halo;
      ctx.fillRect(0, 0, w, h);
      for (let j = 0; j < 82; j++) {
        let x = ((j * 0.6180339 + t * (0.003 + 0.001 * (j % 6))) % 1) * w,
          y = (0.5 + 0.49 * sin(j * 71 + t * 0.26)) * h;
        ctx.fillStyle =
          "rgba(193,218,255," + (0.35 + 0.3 * sin(j + t * 1.3)) + ")";
        ctx.fillRect(x, y, 1 + (j % 2), 1 + (j % 2));
      }
      const grad = ctx.createLinearGradient(w * 0.25, 0, w, 0);
      [
        "#5831ff",
        "#9762ff",
        "#fa65e8",
        "#9671ff",
        "#578cff",
        "#48ffed",
        "#8386ff",
      ].forEach((c, i) => grad.addColorStop(i / 6, c));
      ctx.strokeStyle = grad;
      for (let j = 0; j < 36; j++) {
        let f = j / 35;
        ctx.globalAlpha = 0.12 + 0.14 * f;
        ctx.lineWidth = 0.85;
        ctx.beginPath();
        for (let i = 0; i <= 115; i++) {
          let x = i / 115,
            y =
              0.53 +
              0.28 * sin(10 * x + t * 0.63 + f * 2) +
              0.18 * cos(x * 17 - t * 0.79 + f * 3) +
              dy * 0.14;
          ctx.lineTo(x * w, y * h);
        }
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      let angle = t * 0.43 + dx * 0.8,
        ca = cos(angle),
        sa = sin(angle),
        tilt = 0.86 + sin(0.5 * t) * 0.31 + dy * 0.55,
        ct = cos(tilt),
        st = sin(tilt);
      function point(u: number, v: number) {
        let k = 3 * u + t * 0.53,
          r = 0.78 + 0.25 * cos(k) + 0.17 * cos(v),
          x = r * cos(2 * u),
          y = r * sin(2 * u),
          z = 0.42 * sin(k) + 0.17 * sin(v);
        let X = x * ca - y * sa,
          Y = x * sa + y * ca,
          Z = Y * st + z * ct,
          s = R * (1 + 0.12 * Z + 0.12 * burst);
        return [cx + X * s * 1.38, cy + (Y * ct - z * st) * s, Z];
      }
      let count = 22,
        N = 158;
      for (let j = 0; j < count; j++) {
        let v = (2 * PI * j) / count;
        ctx.beginPath();
        for (let i = 0; i <= N; i++) {
          let u = (i * 2 * PI) / N,
            P = point(u, v + 4 * u + t * 0.85);
          ctx.lineTo(P[0], P[1]);
        }
        ctx.globalAlpha = 0.34 + 0.21 * cos(v + t);
        ctx.lineWidth = 0.75 + 0.38 * sin(v + t);
        ctx.stroke();
      }
      for (let i = 0; i < 66; i++) {
        let u = i * 0.375 + t * (0.22 + 0.04 * (i % 4)),
          P = point(u, 8 * i + t),
          size = 1.2 + 0.74 * P[2];
        ctx.globalAlpha = 0.58 + 0.36 * sin(i + t * 2);
        ctx.fillStyle = i % 3 ? "#96eaff" : "#ffcafa";
        ctx.beginPath();
        ctx.arc(P[0], P[1], size, 0, 2 * PI);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";
    }

    const size = new ResizeObserver(() => drawRibbon(clock));
    if (ribbon.parentElement) size.observe(ribbon.parentElement);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerdown", pulse);
    frame = requestAnimationFrame(tick);
    return () => {
      size.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerdown", pulse);
    };
  }, []);
  return <canvas className="ribbon" aria-hidden ref={ref} />;
}
