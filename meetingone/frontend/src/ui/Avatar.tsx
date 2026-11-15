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

export function Avatar({ name, id, size }: { name: string | null | undefined; id?: string | number | null; size?: number }) {
  const style = size ? { width: size, height: size, fontSize: Math.max(9, Math.round(size * 0.36)) } : undefined;
  if (!name) return <span className="avatar av-none" style={style} title="?">?</span>;
  return <span className={`avatar ${tone(id ?? name)}`} style={style} title={name}>{initials(name)}</span>;
}
