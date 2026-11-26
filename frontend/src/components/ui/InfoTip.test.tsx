import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { InfoTip } from "./InfoTip";
import { Panel } from "./Panel";

describe("InfoTip", () => {
  it("opens on click, closes on a second click, Escape or a click outside, and returns focus on Escape", () => {
    render(<><InfoTip label="spend limit">The most a plan may cost.</InfoTip><button>elsewhere</button></>);
    const trigger = screen.getByRole("button", { name: "More information: spend limit" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("note")).not.toBeInTheDocument();

    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const note = screen.getByRole("note", { name: "spend limit" });
    expect(note).toHaveTextContent("The most a plan may cost.");
    expect(trigger).toHaveAttribute("aria-controls", note.id);

    fireEvent.click(trigger);
    expect(screen.queryByRole("note")).not.toBeInTheDocument();

    fireEvent.click(trigger);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();

    fireEvent.click(trigger);
    fireEvent.pointerDown(screen.getByRole("button", { name: "elsewhere" }));
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("a panel shows its explanation behind the i instead of as a paragraph", () => {
    render(<Panel title="Checks" info="All four must pass.">body</Panel>);
    expect(screen.queryByText("All four must pass.")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "More information: Checks" }));
    expect(screen.getByRole("note", { name: "Checks" })).toHaveTextContent("All four must pass.");
  });
});
