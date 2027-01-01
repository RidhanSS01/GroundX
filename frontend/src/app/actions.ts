"use server";

import { updateTag } from "next/cache";

/** Called after a document's review state changes so the library shows the new state immediately. */
export async function refreshKb(): Promise<void> {
  updateTag("kb");
}
