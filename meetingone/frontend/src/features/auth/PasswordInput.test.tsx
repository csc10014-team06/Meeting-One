import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { t } from "@/i18n";
import { PasswordInput } from "./AuthLayout";

describe("PasswordInput", () => {
  it("hides the password by default and shows it on request", () => {
    render(<label>{t.auth.password}<PasswordInput id="p" defaultValue="secret12" /></label>);
    const input = screen.getByLabelText(t.auth.password) as HTMLInputElement;
    expect(input.type).toBe("password");
    fireEvent.click(screen.getByRole("button", { name: t.auth.showPass }));
    expect(input.type).toBe("text");
    fireEvent.click(screen.getByRole("button", { name: t.auth.hidePass }));
    expect(input.type).toBe("password");
  });
});
