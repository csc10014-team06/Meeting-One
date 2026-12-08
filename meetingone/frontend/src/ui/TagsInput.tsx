import { t } from "@/i18n";
import { useState } from "react";
import { Icon } from "./Icon";

/** Nicknames: the server keeps at most 10, each at most 60 characters (backend/schemas/auth.py), so the input does too. */
export function TagsInput({ id, value, onChange, placeholder, max = 10, maxLength = 60 }: {
  id?: string; value: string[]; onChange: (v: string[]) => void; placeholder?: string; max?: number; maxLength?: number;
}) {
  const [draft, setDraft] = useState("");
  const full = value.length >= max;
  const add = () => {
    const v = draft.trim();
    if (v && !full && !value.some((x) => x.toLowerCase() === v.toLowerCase())) onChange([...value, v]);
    setDraft("");
  };
  return (
    <div className="tags-input">
      {value.map((tag) => (
        <span key={tag} className="tag">
          {tag}
          <button type="button" aria-label={t.a11y.removeTag(tag)} onClick={() => onChange(value.filter((x) => x !== tag))}>
            <Icon name="x" size={12} />
          </button>
        </span>
      ))}
      <input
        id={id}
        value={draft}
        placeholder={full ? t.a11y.tagsFull(max) : placeholder}
        maxLength={maxLength}
        disabled={full && !draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={add}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === ",") {
            e.preventDefault();
            add();
          }
          if (e.key === "Backspace" && !draft && value.length) onChange(value.slice(0, -1));
        }}
      />
    </div>
  );
}
