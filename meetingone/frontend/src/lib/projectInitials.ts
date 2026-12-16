/** Two-letter mark for a project, as in the Figma redesign ("CS252 · MeetingOne" -> "CS", "Computer Vision" -> "CV").
 *  Words without a letter (such as "·" or "-") are skipped. A first word that starts with an acronym ("CS252",
 *  "CLB") gives its first two letters; otherwise the first letters of the first two words are used. */
export function projectInitials(name: string): string {
  const words = name.split(/\s+/).filter((w) => /\p{L}/u.test(w));
  if (!words.length) return "?";
  const letters = (w: string) => w.replace(/[^\p{L}]/gu, "");
  const first = letters(words[0]);
  const acronym = first.match(/^\p{Lu}{2,}/u);
  if (acronym || words.length === 1) return first.slice(0, 2).toUpperCase();
  return (first[0] + letters(words[1])[0]).toUpperCase();
}
