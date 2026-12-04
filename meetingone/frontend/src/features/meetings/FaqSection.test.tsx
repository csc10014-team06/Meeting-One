import { render, screen } from "@testing-library/react";
import { en } from "@/strings.en";
import { vi } from "@/strings.vi";
import { FaqSection } from "./FaqSection";

describe("Home FAQ", () => {
  it("has the same questions in Vietnamese and English", () => {
    expect(vi.faq.items.length).toBe(en.faq.items.length);
    expect(vi.faq.items.length).toBeGreaterThanOrEqual(8);
  });

  it("has no empty question or answer", () => {
    for (const f of [vi.faq, en.faq]) {
      expect(f.title.trim()).not.toBe("");
      for (const x of f.items) {
        expect(x.q.trim()).not.toBe("");
        expect(x.a.trim()).not.toBe("");
      }
    }
  });

  it("never writes a bare “Nhật” (N.Nhật / M.Nhật rule)", () => {
    const text = JSON.stringify([vi.faq, en.faq, vi.guests.errDup("x"), en.guests.errDup("x")]);
    expect(text.replace(/[NM]\.Nhật/g, "")).not.toMatch(/Nhật/);
  });

  it("renders one closed <details> per question with its summary", () => {
    const { container } = render(<FaqSection faq={en.faq} />);
    expect(screen.getByRole("heading", { name: en.faq.title })).toBeInTheDocument();
    const items = container.querySelectorAll("details");
    expect(items).toHaveLength(en.faq.items.length);
    en.faq.items.forEach((x, i) => {
      expect(items[i].querySelector("summary")).toHaveTextContent(x.q);
      expect(items[i].open).toBe(false);
    });
  });
});
