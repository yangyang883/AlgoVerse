import { test, expect, type Page } from "@playwright/test";
import { buildConfig, initialDraft } from "../../src/lib/config";
import type {
  ExperimentConfig,
  ExperimentResult,
  ParseResult,
} from "../../src/types/contracts";

const config = buildConfig({ ...initialDraft(), values: "3, 1, 2" });
async function submit(page: Page, text: string) {
  await page.getByLabel("排序需求", { exact: true }).fill(text);
  const response = page.waitForResponse(
    (r) => r.url().endsWith("/experiments/parse"),
    { timeout: 125_000 },
  );
  await page.getByRole("button", { name: "解析需求", exact: true }).click();
  return response;
}
async function execute(page: Page): Promise<ExperimentResult> {
  await page.getByRole("button", { name: "确认配置", exact: true }).click();
  const response = page.waitForResponse((r) =>
    r.url().endsWith("/experiments/run"),
  );
  await page.getByRole("button", { name: "▶ 运行实验", exact: true }).click();
  const result = (await (await response).json()).data;
  await expect(page.getByTestId("run-id")).toHaveText(result.run_id);
  expect(result.validation.valid).toBe(true);
  return result;
}
async function fixture(page: Page, proposal: ExperimentConfig) {
  // UI contract test only: explicit mock source. Execution/SQLite remain real HTTP.
  await page.route("**/api/v1/experiments/parse", (route) =>
    route.fulfill({
      json: {
        data: {
          config: proposal,
          source: "mock",
          requires_confirmation: true,
          session_id: null,
        },
        error: null,
        request_id: "contract-fixture",
      },
    }),
  );
}
test.beforeEach(async ({ page }) => {
  await page.goto("/");
});

test("contract fixture (not Qwen): review, cancel, explicit confirmation and real execution", async ({
  page,
}) => {
  await fixture(page, config);
  let runs = 0;
  page.on("request", (r) => {
    if (r.url().endsWith("/experiments/run")) runs++;
  });
  await submit(page, "用冒泡排序对 3、1、2 排序");
  await expect(
    page.getByRole("region", { name: "解析配置预览" }),
  ).toContainText("mock 来源");
  await expect(
    page.getByRole("button", { name: "▶ 运行实验", exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "确认配置", exact: true }),
  ).toBeDisabled();
  expect(runs).toBe(0);
  await page.getByRole("button", { name: "取消预览" }).click();
  await expect(page.locator("#values")).toHaveValue(initialDraft().values);
  await submit(page, "用冒泡排序对 3、1、2 排序");
  await page.getByRole("button", { name: "采用配置", exact: true }).click();
  await expect(page.locator("#values")).toHaveValue("3, 1, 2");
  await expect(
    page.getByRole("button", { name: "▶ 运行实验", exact: true }),
  ).toBeDisabled();
  expect(runs).toBe(0);
  const result = await execute(page);
  expect(result.output).toEqual([1, 2, 3]);
  expect(runs).toBe(1);
  await page.getByRole("button", { name: "单步 →" }).click();
  await expect(page.getByTestId("step-counter")).toContainText("事件 1 /");
  await page.getByRole("button", { name: "回查", exact: true }).click();
  await expect(
    page.getByText("已从 SQLite 回查。", { exact: false }),
  ).toBeVisible();
});

test("contract fixture (not Qwen): follow-up applies only checked fields and preserves previous run", async ({
  page,
  request,
}) => {
  const base = buildConfig({
    ...initialDraft(),
    inputMode: "generated",
    size: 6,
  });
  await fixture(page, base);
  await submit(page, "冒泡排序 6 项随机数据");
  await page.getByRole("button", { name: "采用配置", exact: true }).click();
  const first = await execute(page);
  const revision = {
    ...base,
    input: {
      ...base.input!,
      size: 8,
      seed: 999,
      distribution: "reversed" as const,
    },
  };
  await page.unroute("**/api/v1/experiments/parse");
  await fixture(page, revision);
  const http = await submit(page, "只把规模改成 8");
  const body = http.request().postDataJSON();
  expect(body.preview_only).toBe(true);
  expect(body.session_id).toBeTruthy();
  const before = (
    await (await request.get(`/api/v1/conversations/${body.session_id}`)).json()
  ).data;
  expect(before.last_config).toEqual(first.config);
  await expect(
    page.getByRole("button", { name: "采用配置", exact: true }),
  ).toBeDisabled();
  await page
    .locator(".proposal-change")
    .filter({ hasText: "数据规模" })
    .getByRole("checkbox")
    .check();
  await page.getByRole("button", { name: "采用配置", exact: true }).click();
  const next = await execute(page);
  expect(next.config).toEqual({
    ...first.config,
    input: { ...first.config.input!, size: 8 },
  });
  const after = (
    await (await request.get(`/api/v1/conversations/${body.session_id}`)).json()
  ).data;
  expect(after.modified_fields).toEqual(["input.size"]);
  await page.getByLabel("历史实验回查").fill(first.run_id);
  await page.getByRole("button", { name: "回查", exact: true }).click();
  await expect(page.getByTestId("run-id")).toHaveText(first.run_id);
});

for (const [status, code] of [
  [409, "CONTEXT_CONFLICT"],
  [422, "VALIDATION_ERROR"],
  [503, "MODEL_UNAVAILABLE"],
  [504, "MODEL_TIMEOUT"],
] as const) {
  test(`injected parse HTTP ${status}: preserve request, show request ID, allow retry`, async ({
    page,
  }) => {
    await page.route("**/api/v1/experiments/parse", (route) =>
      route.fulfill({
        status,
        json: {
          data: null,
          error: { code, message: "Parse unavailable" },
          request_id: `parse-${status}`,
        },
      }),
    );
    await submit(page, "用冒泡排序对 3、1、2 排序");
    await expect(page.getByRole("alert")).toContainText(`HTTP ${status}`);
    await expect(page.getByRole("alert")).toContainText(`parse-${status}`);
    await expect(page.getByLabel("排序需求", { exact: true })).toHaveValue(
      "用冒泡排序对 3、1、2 排序",
    );
    await expect(
      page.getByRole("button", { name: "解析需求", exact: true }),
    ).toBeEnabled();
    await expect(
      page.getByRole("button", { name: "▶ 运行实验", exact: true }),
    ).toBeDisabled();
  });
}

test("real Qwen: natural language to preview, confirm, run, playback and SQLite", async ({
  page,
}, testInfo) => {
  test.skip(
    !process.env.E2E_REAL_PARSE,
    "Requires actual QWEN_* configuration; no mock fallback",
  );
  test.setTimeout(240_000);
  const http = await submit(
    page,
    "请用冒泡排序把数组 [3, 1, 2] 从小到大排序，开启动画。",
  );
  expect(http.status()).toBe(200);
  const parsed: ParseResult = (await http.json()).data;
  expect(parsed.source).toBe("qwen");
  expect(parsed.config.algorithm).toBe("bubble_sort");
  expect(parsed.config.input?.values).toEqual([3, 1, 2]);
  await expect(
    page.getByRole("button", { name: "▶ 运行实验", exact: true }),
  ).toBeDisabled();
  await page.screenshot({
    path: testInfo.outputPath("qwen-preview.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "采用配置", exact: true }).click();
  const result = await execute(page);
  expect(result.output).toEqual([1, 2, 3]);
  await page.getByRole("button", { name: "▶ 播放", exact: true }).click();
  await expect(page.getByTestId("event-label")).toHaveText("排序完成", {
    timeout: 20_000,
  });
  await page.getByRole("button", { name: "回查", exact: true }).click();
  await expect(
    page.getByText("已从 SQLite 回查。", { exact: false }),
  ).toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath("qwen-complete.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: testInfo.outputPath("qwen-mobile.png"),
    fullPage: true,
  });
  await testInfo.attach("real-qwen-result", {
    body: JSON.stringify(
      {
        source: parsed.source,
        run_id: result.run_id,
        request_id: http.headers()["x-request-id"],
        config: result.config,
        output: result.output,
        validation: result.validation,
      },
      null,
      2,
    ),
    contentType: "application/json",
  });
});

test("real Qwen follow-up: only size changes after explicit selection", async ({
  page,
}) => {
  test.skip(
    !process.env.E2E_REAL_PARSE,
    "Requires actual QWEN_* configuration; no mock fallback",
  );
  test.setTimeout(240_000);
  await page.getByLabel("数据来源").selectOption("generated");
  await page.getByLabel("数据规模", { exact: true }).fill("6");
  const first = await execute(page);
  await page.getByLabel("基于上次确认配置追问").check();
  const http = await submit(
    page,
    "保持上次排序算法、数据分布和种子不变，只把生成数组的规模改为 8，继续开启动画。",
  );
  expect(http.status()).toBe(200);
  expect((await http.json()).data.source).toBe("qwen");
  await page
    .locator(".proposal-change")
    .filter({ hasText: "数据规模" })
    .getByRole("checkbox")
    .check();
  await page.getByRole("button", { name: "采用配置", exact: true }).click();
  const next = await execute(page);
  expect(next.config).toEqual({
    ...first.config,
    input: { ...first.config.input!, size: 8 },
  });
});

test("unconfigured real model returns 503 without inventing a configuration", async ({
  page,
}, testInfo) => {
  test.skip(
    !process.env.E2E_EXPECT_NO_QWEN,
    "Only run when local Qwen credentials are absent",
  );
  const http = await submit(page, "请用冒泡排序把数组 [3, 1, 2] 从小到大排序");
  expect(http.status()).toBe(503);
  await expect(page.getByRole("alert")).toContainText("MODEL_UNAVAILABLE");
  await expect(
    page.getByRole("button", { name: "▶ 运行实验", exact: true }),
  ).toBeDisabled();
  await page.screenshot({
    path: testInfo.outputPath("real-parse-unconfigured.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: testInfo.outputPath("real-parse-mobile.png"),
    fullPage: true,
  });
});
