import { useUser } from "@/app/AuthProvider";
import { Card } from "@/ui";

/** Temporary page for routes whose screen is not built yet. */
export function Placeholder({ title }: { title: string }) {
  const user = useUser();
  return (
    <>
      <h1 className="page-title">{title}</h1>
      <Card className="p-6">
        <p className="lead">Xin chào {user.display_name}. Màn hình này đang được xây dựng.</p>
      </Card>
    </>
  );
}
