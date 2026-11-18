import { Link } from "react-router-dom";
import { Empty } from "@/components/ui/states";

export default function NotFound() {
  return (
    <div className="p-10">
      <Empty title="Page not found" body="This address does not exist in ELAS Lab." action={<Link to="/" className="text-sm text-accent underline">Back to the dashboard</Link>} />
    </div>
  );
}
