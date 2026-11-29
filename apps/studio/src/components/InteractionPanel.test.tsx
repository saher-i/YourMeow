import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { InteractionPanel } from "./InteractionPanel";
import type { InteractionView } from "../types";
const view: InteractionView = {
  mode: "work",
  title: "Private workspace",
  can_send: false,
  expanded: true,
  setup_action: "configure",
  setup_submit_label: "Review setup",
  setup_schema: {
    type: "object",
    properties: {
      subject: { type: "string", title: "Subject" },
      price: {
        anyOf: [{ type: "number", minimum: 0 }, { type: "null" }],
        title: "Price",
      },
      permission: { type: "boolean", title: "Permission", default: false },
    },
  },
};
describe("consumer interaction controls", () => {
  it("submits generic setup while preserving zero and unknown values", () => {
    const action = vi.fn();
    const { container } = render(
      <InteractionPanel view={view} disabled={false} onAction={action} />,
    );
    fireEvent.change(screen.getByLabelText("Subject"), {
      target: { value: "Study" },
    });
    fireEvent.change(screen.getByLabelText("Price"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByLabelText("Permission"));
    fireEvent.submit(container.querySelector("form")!);
    expect(action).toHaveBeenLastCalledWith("configure", {
      subject: "Study",
      price: 0,
      permission: true,
    });
    fireEvent.change(screen.getByLabelText("Price"), { target: { value: "" } });
    fireEvent.submit(container.querySelector("form")!);
    expect(action.mock.lastCall?.[1].price).toBeNull();
  });
  it("confirms guarded controls and disables actions during execution", () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false),
      action = vi.fn();
    const v = {
      ...view,
      setup_schema: null,
      actions: [
        { id: "finish", label: "Finish", confirm: "Confirm local change?" },
      ],
    };
    const { rerender } = render(
      <InteractionPanel view={v} disabled={false} onAction={action} />,
    );
    fireEvent.click(screen.getByText("Finish"));
    expect(action).not.toHaveBeenCalled();
    confirm.mockReturnValue(true);
    fireEvent.click(screen.getByText("Finish"));
    expect(action).toHaveBeenCalledWith("finish");
    rerender(
      <InteractionPanel
        view={{
          ...v,
          actions: [
            { ...v.actions[0], payload: { offer_id: "reviewed-offer" } },
          ],
        }}
        disabled={false}
        onAction={action}
      />,
    );
    fireEvent.click(screen.getByText("Finish"));
    expect(action).toHaveBeenLastCalledWith("finish", {
      offer_id: "reviewed-offer",
    });
    rerender(<InteractionPanel view={v} disabled={true} onAction={action} />);
    expect(screen.getByText("Finish")).toBeDisabled();
    confirm.mockRestore();
  });
  it("renders retained private summaries and omits empty default panels", () => {
    const { rerender, container } = render(
      <InteractionPanel
        view={{ mode: "default", can_send: true }}
        disabled={false}
        onAction={() => {}}
      />,
    );
    expect(container).toBeEmptyDOMElement();
    rerender(
      <InteractionPanel
        view={{
          ...view,
          setup_schema: null,
          summary: { result: 28 },
          summary_title: "Review",
        }}
        disabled={false}
        onAction={() => {}}
      />,
    );
    expect(screen.getByRole("region", { name: "Review" })).toHaveTextContent(
      '"result": 28',
    );
  });
});

it("shows editable example JSON and submits the exact object", () => {
  const action = vi.fn();
  const example = { subject: "Your subject", price: null, permission: false };
  const { container } = render(
    <InteractionPanel
      view={{ ...view, setup_format: "json", setup_example: example }}
      disabled={false}
      onAction={action}
    />,
  );
  expect(
    JSON.parse(
      (screen.getByLabelText("Setup JSON") as HTMLTextAreaElement).value,
    ),
  ).toEqual(example);
  expect(screen.getByText("Expected JSON format")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Setup JSON"), {
    target: { value: '{"subject":"Study","price":0,"permission":false}' },
  });
  fireEvent.submit(container.querySelector("form")!);
  expect(action).toHaveBeenCalledWith("configure", {
    subject: "Study",
    price: 0,
    permission: false,
  });
});

it("rejects malformed and non-object JSON and preserves edits between input modes", () => {
  const action = vi.fn();
  const { container } = render(
    <InteractionPanel
      view={{ ...view, setup_format: "json" }}
      disabled={false}
      onAction={action}
    />,
  );
  for (const raw of ['{"subject":', "[]", "null", "12"]) {
    fireEvent.change(screen.getByLabelText("Setup JSON"), {
      target: { value: raw },
    });
    fireEvent.submit(container.querySelector("form")!);
    expect(screen.getByRole("alert")).toBeInTheDocument();
  }
  expect(action).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Setup JSON"), {
    target: { value: '{"subject":"Saved draft","price":null}' },
  });
  fireEvent.change(screen.getByLabelText("Setup input format"), {
    target: { value: "form" },
  });
  expect(screen.getByLabelText("Subject")).toHaveValue("Saved draft");
  fireEvent.change(screen.getByLabelText("Setup input format"), {
    target: { value: "json" },
  });
  expect(
    JSON.parse(
      (screen.getByLabelText("Setup JSON") as HTMLTextAreaElement).value,
    ).price,
  ).toBeNull();
});
