import { redirect } from "next/navigation";

// History moved into the chat sidebar.
export default function HistoryRedirect() {
  redirect("/chat");
}
