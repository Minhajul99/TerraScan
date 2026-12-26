import { fireEvent, render, screen } from "@testing-library/react";

import { TermTip } from "./Tip";

test("explains a word with the mouse and with the keyboard", () => {
  render(<TermTip term="high" />);
  const button = screen.getByRole("button", { name: "About: High severity" });
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();

  fireEvent.mouseEnter(button);
  expect(screen.getByRole("tooltip")).toHaveTextContent(/Most of the plants/);
  expect(button).toHaveAccessibleDescription(/Most of the plants/);
  fireEvent.mouseLeave(button);
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();

  fireEvent.focus(button);
  expect(screen.getByRole("tooltip")).toBeVisible();
  fireEvent.keyDown(window, { key: "Escape" });
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
});

test("does not stay behind when the page scrolls", () => {
  render(<TermTip term="low" />);
  fireEvent.click(screen.getByRole("button"));
  expect(screen.getByRole("tooltip")).toBeVisible();
  fireEvent.scroll(window);
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
});
