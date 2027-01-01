import { ImageResponse } from "next/og";

export const alt = "GroundX · Answers you can check";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpengraphImage() {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 28, padding: 80, background: "#0b0d10", color: "#e7eaee" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
          <svg width="56" height="56" viewBox="0 0 22 22">
            <rect x="3" y="3" width="16" height="12" rx="3" fill="none" stroke="#e7eaee" strokeWidth="1.6" />
            <line x1="3" y1="19" x2="19" y2="19" stroke="#3ddc97" strokeWidth="2.2" strokeLinecap="round" />
          </svg>
          <div style={{ fontSize: 44, fontWeight: 600 }}>GroundX</div>
        </div>
        <div style={{ fontSize: 92, fontWeight: 600, lineHeight: 1.02, letterSpacing: -3 }}>Answers you can check.</div>
        <div style={{ fontSize: 32, color: "#b8c0ca", maxWidth: 900 }}>Cited, grounded study answers with the retrieval trace one click away.</div>
      </div>
    ),
    size,
  );
}
