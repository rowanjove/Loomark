export function isTauriApp(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

export async function pickBackupSavePath(): Promise<string | null> {
  if (!isTauriApp()) return null;
  const { save } = await import("@tauri-apps/plugin-dialog");
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
  const selected = await save({
    defaultPath: `loomark-backup-${stamp}.zip`,
    filters: [{ name: "Loomark Backup", extensions: ["zip"] }]
  });
  return selected ?? null;
}

export async function pickBackupOpenPath(): Promise<string | null> {
  if (!isTauriApp()) return null;
  const { open } = await import("@tauri-apps/plugin-dialog");
  const selected = await open({
    multiple: false,
    filters: [{ name: "Loomark Backup", extensions: ["zip"] }]
  });
  if (!selected || Array.isArray(selected)) return null;
  return selected;
}
