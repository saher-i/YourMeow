import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, it, expect, vi } from "vitest";
import { Settings } from "./Settings";
const model = {
  provider: "lmstudio",
  name: "liquid/lfm2.5-1.2b",
  base_url: "http://127.0.0.1:1234/v1",
  temperature: 0,
  max_tokens: 512,
};
const agent = {
  id: "generic",
  name: "Agent",
  description: "",
  examples: [],
  model,
};
const list = [model.name, "qwen/qwen3.5-9b"];
afterEach(() => vi.unstubAllGlobals());

describe("discovered LM Studio models", () => {
  it("selects a discovered identifier while preserving other settings", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ models: list }) });
    vi.stubGlobal("fetch", fetcher);
    const apply = vi.fn();
    render(
      <Settings
        agent={agent}
        model={model}
        allowCloud={false}
        onApply={apply}
        onClose={() => {}}
      />,
    );
    await screen.findByRole("option", { name: list[1] });
    fireEvent.change(
      screen.getByRole("combobox", { name: "Available LM Studio models" }),
      { target: { value: list[1] } },
    );
    expect(
      screen.getByRole("textbox", { name: "Model identifier" }),
    ).toHaveValue(list[1]);
    fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
    expect(apply).toHaveBeenCalledWith({ ...model, name: list[1] }, false);
    expect(JSON.parse(fetcher.mock.calls[0][1].body)).toEqual({
      provider: "lmstudio",
      base_url: model.base_url,
    });
  });
  it("retains custom identifiers when discovery fails and allows explicit refresh", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        json: async () => ({
          detail: "Cannot reach LM Studio; check its server.",
        }),
      })
      .mockResolvedValue({ ok: true, json: async () => ({ models: list }) });
    vi.stubGlobal("fetch", fetcher);
    const apply = vi.fn();
    render(
      <Settings
        agent={agent}
        model={model}
        allowCloud={false}
        onApply={apply}
        onClose={() => {}}
      />,
    );
    await screen.findByText(/Cannot reach LM Studio/);
    fireEvent.change(
      screen.getByRole("textbox", { name: "Model identifier" }),
      { target: { value: "my/custom-alias" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Refresh models" }));
    await screen.findByRole("option", { name: list[1] });
    expect(
      screen.getByRole("textbox", { name: "Model identifier" }),
    ).toHaveValue("my/custom-alias");
    fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
    expect(apply).toHaveBeenCalledWith(
      { ...model, name: "my/custom-alias" },
      false,
    );
  });
  it("does not discover other providers or send credentials", async () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    render(
      <Settings
        agent={agent}
        model={{ ...model, provider: "mock" }}
        allowCloud={false}
        onApply={() => {}}
        onClose={() => {}}
      />,
    );
    expect(
      screen.queryByLabelText("Available LM Studio models"),
    ).not.toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 300));
    expect(fetcher).not.toHaveBeenCalled();
  });
  it("ignores stale discovery responses after changing endpoint", async () => {
    let resolve: (value: unknown) => void = () => {};
    const fetcher = vi
      .fn()
      .mockImplementationOnce(
        () =>
          new Promise((r) => {
            resolve = r;
          }),
      )
      .mockResolvedValue({
        ok: true,
        json: async () => ({ models: ["new-server-model"] }),
      });
    vi.stubGlobal("fetch", fetcher);
    render(
      <Settings
        agent={agent}
        model={model}
        allowCloud={false}
        onApply={() => {}}
        onClose={() => {}}
      />,
    );
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByRole("textbox", { name: /Base URL/ }), {
      target: { value: "http://localhost:4321/v1" },
    });
    await screen.findByRole("option", { name: "new-server-model" });
    resolve({ ok: true, json: async () => ({ models: ["stale-model"] }) });
    await waitFor(() =>
      expect(
        screen.queryByRole("option", { name: "stale-model" }),
      ).not.toBeInTheDocument(),
    );
    expect(
      screen.getByRole("textbox", { name: "Model identifier" }),
    ).toHaveValue(model.name);
  });
});

it("only offers thinking modes advertised for the selected model", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => ({
      ok: true,
      json: async () =>
        url.endsWith("inference-capabilities")
          ? { thinking_modes: ["off", "on"], thinking_default: "on" }
          : { models: list },
    })),
  );
  const apply = vi.fn();
  render(
    <Settings
      agent={agent}
      model={model}
      allowCloud={false}
      onApply={apply}
      onClose={() => {}}
    />,
  );
  const thinking = await screen.findByRole("combobox", {
    name: "Thinking mode",
  });
  fireEvent.change(thinking, { target: { value: "off" } });
  fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
  expect(apply).toHaveBeenCalledWith(
    { ...model, inference: { thinking: "off" } },
    false,
  );
});
