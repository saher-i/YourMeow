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

it("locks model and provider for an agent-owned allowlist without restricting generic agents", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      json: async () => ({ models: [model.name] }),
    })),
  );
  render(
    <Settings
      agent={{ ...agent, allowed_models: [[model.provider, model.name]] }}
      model={model}
      allowCloud={false}
      onApply={() => {}}
      onClose={() => {}}
    />,
  );
  expect(screen.getByLabelText("Provider", { exact: true })).toBeDisabled();
  expect(
    screen.getByLabelText("Model identifier", { exact: true }),
  ).toBeDisabled();
  expect(
    screen.queryByRole("option", { name: "Custom model identifier" }),
  ).not.toBeInTheDocument();
});

it("keeps planner selection independent and disables Adaptive when PlanCat is off", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url, opts) => ({
      ok: true,
      json: async () => ({
        models:
          JSON.parse(opts.body).role === "planner" ? list : ["qwen/qwen3.5-9b"],
        thinking_modes: ["off", "on"],
      }),
    })),
  );
  const planning = {
    enabled: true,
    reasoning_mode: "adaptive" as const,
    model,
    timeout_seconds: 30,
  };
  const qwen = { ...model, name: "qwen/qwen3.5-9b" };
  const apply = vi.fn();
  render(
    <Settings
      agent={{
        ...agent,
        model: qwen,
        allowed_models: [[qwen.provider, qwen.name]],
        planning,
      }}
      model={qwen}
      allowCloud={false}
      onApply={apply}
      onClose={() => {}}
    />,
  );
  expect(screen.getByLabelText("Enable PlanCat")).toBeChecked();
  expect(screen.getByLabelText("Executor reasoning")).toHaveValue("adaptive");
  expect(screen.getByLabelText("Planner model")).toHaveValue(model.name);
  expect(screen.getByLabelText("Model identifier")).toBeDisabled();
  await waitFor(() =>
    expect(
      screen.getByLabelText("Planner model").querySelectorAll("option"),
    ).toHaveLength(2),
  );
  fireEvent.change(screen.getByLabelText("Executor reasoning"), {
    target: { value: "on" },
  });
  fireEvent.click(screen.getByLabelText("Enable PlanCat"));
  expect(
    screen.queryByRole("option", { name: /Adaptive/ }),
  ).not.toBeInTheDocument();
  expect(screen.getByLabelText("Executor reasoning")).toHaveValue("on");
  fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
  expect(apply).toHaveBeenCalledWith(qwen, false, {
    ...planning,
    enabled: false,
    reasoning_mode: "on",
  });
});

it("switches independent planner presets without leaking Qwen thinking OFF into Liquid", () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      json: async () => ({ models: list, thinking_modes: ["off", "on"] }),
    })),
  );
  const qwen = {
    ...model,
    name: "qwen/qwen3.5-9b",
    inference: { thinking: "off" as const },
    max_tokens: 1024,
  };
  const liquid = { ...model, inference: null, max_tokens: 1024 };
  const executor = {
    ...qwen,
    inference: { thinking: "on" as const },
    max_tokens: 4096,
  };
  const apply = vi.fn();
  render(
    <Settings
      agent={{
        ...agent,
        model: executor,
        planner_models: [qwen, liquid],
        planning: {
          enabled: true,
          reasoning_mode: "adaptive",
          model: qwen,
          timeout_seconds: 30,
        },
      }}
      model={executor}
      allowCloud={false}
      onApply={apply}
      onClose={() => {}}
    />,
  );
  const dropdown = screen.getByLabelText("Planner model");
  expect(dropdown.tagName).toBe("SELECT");
  fireEvent.change(dropdown, { target: { value: liquid.name } });
  fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
  expect(apply.mock.calls[0][2].model.inference).toBeNull();
  expect(apply.mock.calls[0][0].inference.thinking).toBe("on");
  fireEvent.change(dropdown, { target: { value: qwen.name } });
  fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
  expect(apply.mock.calls[1][2].model.inference.thinking).toBe("off");
  expect(apply.mock.calls[1][0]).toEqual(executor);
});

it("allows router-only Adaptive and uses configured thinking when both components are disabled", () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      json: async () => ({ models: list, thinking_modes: ["off", "on"] }),
    })),
  );
  const planning = {
    enabled: false,
    reasoning_mode: "adaptive" as const,
    model: { ...model, inference: { thinking: "off" as const } },
    timeout_seconds: 30,
    router: {
      enabled: true,
      model: { ...model, name: "binary-router", max_tokens: 32 },
      timeout_seconds: 15,
    },
  };
  const apply = vi.fn();
  render(
    <Settings
      agent={{ ...agent, planning }}
      model={model}
      allowCloud={false}
      onApply={apply}
      onClose={() => {}}
    />,
  );
  expect(screen.getByLabelText("Enable PlanCat")).not.toBeChecked();
  expect(screen.getByLabelText("Enable Reasoning Router")).toBeEnabled();
  expect(screen.getByLabelText("Executor reasoning")).toHaveValue("adaptive");
  fireEvent.click(screen.getByLabelText("Enable Reasoning Router"));
  expect(screen.getByLabelText("Executor reasoning")).toHaveValue("configured");
  expect(
    screen.queryByRole("option", { name: /Adaptive/ }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByLabelText("Enable PlanCat"));
  expect(screen.getByLabelText("Executor reasoning")).toHaveValue("adaptive");
  fireEvent.change(screen.getByLabelText("Planner thinking"), {
    target: { value: "" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
  expect(apply.mock.calls[0][2].model.inference).toBeNull();
  expect(apply.mock.calls[0][2].router.enabled).toBe(false);
});

it("retains the named-route contract without classifier implementation controls", () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      json: async () => ({ models: [], thinking_modes: [] }),
    })),
  );
  const apply = vi.fn();
  render(
    <Settings
      agent={{
        ...agent,
        planning: {
          enabled: false,
          reasoning_mode: "adaptive",
          model,
          timeout_seconds: 30,
          router: {
            enabled: true,
            route_format: "named_routes",
            model: { ...model, name: "arch-router-1.5b.gguf" },
            timeout_seconds: 15,
          },
        },
      }}
      model={model}
      allowCloud={false}
      onApply={apply}
      onClose={() => {}}
    />,
  );
  expect(screen.getByText("Router output format: named routes.")).toBeVisible();
  expect(
    screen.queryByLabelText("Router implementation"),
  ).not.toBeInTheDocument();
  expect(screen.queryByLabelText("Classifier device")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
  expect(apply.mock.calls[0][2].router.route_format).toBe("named_routes");
});

it("applies the optional structured action strategy without changing the model", () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ models: list }) }),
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
  fireEvent.change(screen.getByLabelText("Tool calling strategy"), {
    target: { value: "structured" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
  expect(apply.mock.calls[0][0]).toEqual({
    ...model,
    tool_calling: "structured",
  });
});

it("discovers MLX Serve models and preserves the structured strategy", async () => {
  const selected = {
    ...model,
    provider: "mlxserve",
    base_url: "http://127.0.0.1:11234/v1",
    name: "org/model",
    tool_calling: "structured" as const,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        models: ["org/model"],
        thinking_modes: ["off", "on"],
      }),
    }),
  );
  const apply = vi.fn();
  render(
    <Settings
      agent={{ ...agent, model: selected }}
      model={selected}
      allowCloud={false}
      onApply={apply}
      onClose={() => {}}
    />,
  );
  expect(
    await screen.findByRole("combobox", { name: "Available MLX Serve models" }),
  ).toBeInTheDocument();
  await screen.findByRole("option", { name: "org/model" });
  fireEvent.click(screen.getByRole("button", { name: "Apply preferences" }));
  expect(apply).toHaveBeenCalledWith(
    expect.objectContaining({
      provider: "mlxserve",
      name: "org/model",
      tool_calling: "structured",
    }),
    false,
  );
});
