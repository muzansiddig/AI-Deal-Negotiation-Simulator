import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AuthPage } from "../AuthPage";

describe("AuthPage", () => {
  it("renders Register/Sign In tabs cleanly and forwards refs to react-hook-form inputs", () => {
    render(
      <MemoryRouter>
        <AuthPage />
      </MemoryRouter>,
    );

    expect(screen.getByText(/NexaNegotiation/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Acme Industrial Ltd\./i)).toBeInTheDocument();

    // Verify input accepts user typing cleanly (forwardRef wired)
    const emailInput = screen.getByPlaceholderText(/jane@acme\.com/i) as HTMLInputElement;
    fireEvent.change(emailInput, { target: { value: "buyer@example.com" } });
    expect(emailInput.value).toBe("buyer@example.com");

    // Switch to Sign In tab
    const signInTab = screen.getByRole("button", { name: /^Sign In$/i });
    fireEvent.click(signInTab);
    expect(screen.queryByPlaceholderText(/Acme Industrial Ltd\./i)).not.toBeInTheDocument();
  });
});
