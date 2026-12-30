// Only the loopback preview server supplies a frozen trading date.
export function previewDate(): string | undefined {
  return typeof document === "undefined"
    ? undefined
    : document.body?.matches("[data-offline-preview]")
      ? document.body.dataset.sampleDate
      : undefined;
}
