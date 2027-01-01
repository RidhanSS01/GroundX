import { Suspense } from "react";
import SignupForm from "@/components/SignupForm";

export default function Page() {
  return (
    <Suspense>
      <SignupForm />
    </Suspense>
  );
}
