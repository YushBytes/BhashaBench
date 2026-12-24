import { TestView } from "@/components/tests/test-view";
import { DEMO } from "@/lib/demo";

export const metadata = { title: "Example result" };

export default function DemoPage() {
  return <TestView initial={DEMO.test} mayEdit={false} demo />;
}
