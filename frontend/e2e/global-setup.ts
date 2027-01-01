import { startStack, stopStack } from "./stack.cjs";

export default async function globalSetup() {
  const state = await startStack();
  return async () => {
    await stopStack(state);
  };
}
