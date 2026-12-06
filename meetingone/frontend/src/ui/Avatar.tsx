import { useState } from "react";

const TONES = ["av-dn", "av-nl", "av-th", "av-qb", "av-ma"];

export function initials(name: string | null | undefined): string {
  if (!name) return "?";
  const parts = name.replace(/[._-]/g, " ").split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function tone(key: string | number): string {
  const s = String(key);
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return TONES[h % TONES.length];
}

/** The person's profile picture (src = avatar_url), else coloured initials. A picture that fails to load falls back
 *  to the initials too. */
export function Avatar({ name, id, size, src }: {
  name: string | null | undefined; id?: string | number | null; size?: number; src?: string | null;
}) {
  const [broken, setBroken] = useState<string | null>(null);
  const style = size ? { width: size, height: size, fontSize: Math.max(9, Math.round(size * 0.36)) } : undefined;
  if (!name) return <span className="avatar av-none" style={style} title="?">?</span>;
  if (src && broken !== src) {
    return (
      <span className="avatar avatar-pic" style={style} title={name}>
        <img src={src} alt="" loading="lazy" onError={() => setBroken(src)} />
      </span>
    );
  }
  return <span className={`avatar ${tone(id ?? name)}`} style={style} title={name}>{initials(name)}</span>;
}
