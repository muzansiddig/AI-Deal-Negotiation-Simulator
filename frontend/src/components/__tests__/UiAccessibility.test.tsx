import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { createRef } from "react";
import { Alert, Button, Input, Select } from "../ui";

describe("UI Design System Accessibility & Ref Forwarding", () => {
  it("renders accessible alert landmark with role=alert", () => {
    render(<Alert variant="error" message="Hard maximum price exceeded." />);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Hard maximum price exceeded.");
  });

  it("forwards refs properly to Input and Select elements for keyboard & form libraries", () => {
    const inputRef = createRef<HTMLInputElement>();
    const selectRef = createRef<HTMLSelectElement>();
    render(
      <div>
        <label htmlFor="unit-price">Unit Price (USD)</label>
        <Input id="unit-price" ref={inputRef} defaultValue="95.00" />
        <label htmlFor="autonomy">Autonomy Mode</label>
        <Select id="autonomy" ref={selectRef} defaultValue="COPILOT">
          <option value="COPILOT">COPILOT</option>
          <option value="SUPERVISED_AUTONOMY">SUPERVISED_AUTONOMY</option>
        </Select>
        <Button disabled>Submit Disabled</Button>
      </div>,
    );

    expect(inputRef.current).toBeInstanceOf(HTMLInputElement);
    expect(inputRef.current?.value).toBe("95.00");
    expect(selectRef.current).toBeInstanceOf(HTMLSelectElement);
    expect(screen.getByLabelText("Unit Price (USD)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit Disabled" })).toBeDisabled();
  });
});
