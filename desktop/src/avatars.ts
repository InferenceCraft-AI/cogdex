/** Ready-made faces for the profile button, drawn here so nothing is downloaded. */

import { OUTPUT_SIZE } from "./photoCrop";

type Hair = "short" | "long" | "bun" | "curly" | "bald" | "tufts";

type Look = {
  id: string;
  label: string;
  background: string;
  skin: string;
  hair: string;
  style: Hair;
  glasses?: boolean;
  beard?: boolean;
};

const LOOKS: Look[] = [
  { id: "short-brown", label: "Short brown hair", background: "#bfe3d3", skin: "#f2c9a5", hair: "#6b4226", style: "short" },
  { id: "long-black", label: "Long black hair", background: "#c9ddf5", skin: "#d9a06f", hair: "#26211f", style: "long" },
  { id: "bun-auburn", label: "Auburn bun", background: "#f6d9c8", skin: "#f7d7bd", hair: "#9a4a2a", style: "bun" },
  { id: "curly-dark", label: "Curly dark hair", background: "#f5e3ae", skin: "#8d5a3b", hair: "#2b1d17", style: "curly" },
  { id: "beard-black", label: "Short hair and beard", background: "#d8d2f0", skin: "#b97a50", hair: "#2a2320", style: "short", beard: true },
  { id: "glasses-blonde", label: "Blonde hair and glasses", background: "#f4cfd8", skin: "#f5d0b0", hair: "#d9a945", style: "long", glasses: true },
  { id: "bald-glasses", label: "Bald with glasses", background: "#cfe8b9", skin: "#c98e63", hair: "#6f6a66", style: "bald", glasses: true },
  { id: "grey-short", label: "Short grey hair", background: "#bfe1ea", skin: "#e8b894", hair: "#b9bcc0", style: "short", glasses: true },
  { id: "grey-bun", label: "Grey bun", background: "#ead7f0", skin: "#a96c47", hair: "#c4c2c0", style: "bun", glasses: true },
  { id: "curly-red", label: "Curly red hair", background: "#cde0d6", skin: "#f8dcc4", hair: "#c05a2b", style: "curly" },
  { id: "child-tufts", label: "Child with tufts", background: "#ffe0b8", skin: "#e2ac80", hair: "#4a3020", style: "tufts" },
  { id: "beard-grey", label: "Grey beard", background: "#d6dbe2", skin: "#7a4a30", hair: "#a8a6a4", style: "bald", beard: true },
];

function face(look: Look): string {
  const { skin, hair, style } = look;
  const behind = {
    long: `<path d="M26 62C22 30 40 18 64 18s42 12 38 44l4 44H22z" fill="${hair}"/>`,
    bun: `<circle cx="64" cy="20" r="14" fill="${hair}"/>`,
    curly: [[34, 46], [40, 30], [54, 22], [72, 22], [88, 30], [94, 46], [30, 62], [98, 62]]
      .map(([x, y]) => `<circle cx="${x}" cy="${y}" r="14" fill="${hair}"/>`)
      .join(""),
    short: "",
    bald: "",
    tufts: `<circle cx="34" cy="40" r="11" fill="${hair}"/><circle cx="94" cy="40" r="11" fill="${hair}"/>`,
  }[style];
  const fringe =
    style === "bald"
      ? ""
      : `<path d="M32 58C30 34 46 26 64 26s34 8 32 32c-8-4-14-11-17-18-9 11-28 17-47 18z" fill="${hair}"/>`;
  const beard = look.beard
    ? `<path d="M34 68c2 26 16 36 30 36s28-10 30-36c-8 12-18 10-30 10s-22 2-30-10z" fill="${hair}"/>`
    : "";
  const glasses = look.glasses
    ? `<g fill="none" stroke="#2f3437" stroke-width="3"><circle cx="50" cy="64" r="10"/><circle cx="78" cy="64" r="10"/><path d="M60 64h8"/></g>`
    : "";
  return [
    `<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 128 128">`,
    `<rect width="128" height="128" fill="${look.background}"/>`,
    behind,
    `<path d="M24 128c2-22 20-30 40-30s38 8 40 30z" fill="#3d5a50"/>`,
    `<rect x="54" y="86" width="20" height="18" rx="8" fill="${skin}"/>`,
    `<circle cx="33" cy="66" r="7" fill="${skin}"/><circle cx="95" cy="66" r="7" fill="${skin}"/>`,
    `<ellipse cx="64" cy="62" rx="31" ry="34" fill="${skin}"/>`,
    beard,
    fringe,
    `<circle cx="50" cy="64" r="3.5" fill="#222"/><circle cx="78" cy="64" r="3.5" fill="#222"/>`,
    `<path d="M54 82q10 8 20 0" fill="none" stroke="#4a2a20" stroke-width="3.5" stroke-linecap="round"/>`,
    glasses,
    `</svg>`,
  ].join("");
}

export const AVATARS = LOOKS.map((look) => ({
  id: look.id,
  label: look.label,
  src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(face(look))}`,
}));

/** The same kind of picture a cropped photo becomes, so it is saved the same way. */
export function avatarPhoto(src: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = OUTPUT_SIZE;
      canvas.height = OUTPUT_SIZE;
      const context = canvas.getContext("2d");
      if (!context) return reject(new Error("Couldn't use that face."));
      context.drawImage(image, 0, 0, OUTPUT_SIZE, OUTPUT_SIZE);
      resolve(canvas.toDataURL("image/jpeg", 0.9));
    };
    image.onerror = () => reject(new Error("Couldn't use that face."));
    image.src = src;
  });
}
