export interface StackState {
  id: string; tmp: string; api: string; web: string; kbDir: string; db: string; collection: string;
  pids: number[]; logs: string; env: Record<string, string>; seed?: unknown;
}
export function startStack(): Promise<StackState>;
export function stopStack(state?: StackState): Promise<void>;
export const STATE_FILE: string;
