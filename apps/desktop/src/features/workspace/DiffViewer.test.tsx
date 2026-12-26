import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DiffViewer } from "./DiffViewer";

describe("DiffViewer", () => {
  it("renders unified diff additions, removals, and hunk headers", () => {
    const sample = [
      "--- a/app.py",
      "+++ b/app.py",
      "@@ -1 +1 @@",
      "-x = 1",
      "+x = 2",
    ].join("\n");

    render(<DiffViewer diff={sample} title="app.py diff" />);
    expect(screen.getByText("app.py diff")).toBeInTheDocument();
    expect(screen.getByText("-x = 1")).toBeInTheDocument();
    expect(screen.getByText("+x = 2")).toBeInTheDocument();
    expect(screen.getByText("@@ -1 +1 @@")).toBeInTheDocument();
  });

  it("renders empty message when diff is blank", () => {
    render(<DiffViewer diff="" />);
    expect(screen.getByText(/no diff changes/i)).toBeInTheDocument();
  });
});
