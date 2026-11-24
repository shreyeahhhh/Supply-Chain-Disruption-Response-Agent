import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { ActionBar, Button, ConfirmDialog, TechnicalDetails } from "@/components/ui";

describe("Button", () => {
  it("shows the in-progress label and blocks clicks while loading", async () => {
    const onClick = vi.fn();
    render(<Button variant="primary" loading loadingText="Approving…" onClick={onClick}>Approve selected plan</Button>);
    const b = screen.getByRole("button", { name: /Approving…/ });
    expect(b).toBeDisabled();
    expect(b).toHaveAttribute("aria-busy", "true");
    await userEvent.setup().click(b);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("has an outlined destructive variant for normal views", () => {
    render(<Button variant="dangerOutline">Reject all plans</Button>);
    expect(screen.getByRole("button", { name: "Reject all plans" }).className).toMatch(/dangerOutline/);
  });
});

describe("ActionBar", () => {
  it("shows a visible, announced reason next to the actions", () => {
    render(<ActionBar hint="Select a plan and write a reason of at least 10 characters"><Button disabled>Approve</Button></ActionBar>);
    expect(screen.getByRole("status")).toHaveTextContent("Select a plan and write a reason");
  });
});

describe("TechnicalDetails", () => {
  it("is collapsed by default and opens on demand", async () => {
    render(<TechnicalDetails><span>index build IB-test</span></TechnicalDetails>);
    const details = screen.getByText("Technical details").closest("details")!;
    expect(details.open).toBe(false);
    await userEvent.setup().click(screen.getByText("Technical details"));
    expect(details.open).toBe(true);
  });
});

describe("ConfirmDialog", () => {
  it("sends the action once even when the confirm button is double-clicked", async () => {
    const onConfirm = vi.fn();
    function Harness() {
      const [open, setOpen] = useState(true);
      return <ConfirmDialog open={open} title="Approve this plan?" confirmLabel="Approve" onConfirm={onConfirm} onCancel={() => setOpen(false)}>x</ConfirmDialog>;
    }
    render(<Harness />);
    await userEvent.setup().dblClick(screen.getByRole("button", { name: "Approve" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });
});
