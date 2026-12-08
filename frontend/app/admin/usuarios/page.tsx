"use client";
import * as React from "react";
import Link from "next/link";
import { Search } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { AdminQueryState, Table } from "@/components/admin/admin-ui";
import { useAdminUsers } from "@/hooks/use-admin";
import { formatDate, formatNumber } from "@/lib/format";

export default function AdminUsersPage() {
  const [q, setQ] = React.useState("");
  const [debounced, setDebounced] = React.useState("");
  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 350);
    return () => clearTimeout(t);
  }, [q]);
  const users = useAdminUsers(debounced);
  return (
    <div>
      <PageHeader title="Usuários" description={users.data ? `${formatNumber(users.data.total)} usuários` : undefined} />
      <div className="relative mb-4 max-w-md">
        <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-muted" />
        <Input placeholder="Buscar por e-mail ou nome" className="pl-9" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Buscar usuários" />
      </div>
      <AdminQueryState isLoading={users.isLoading} error={users.error} />
      {users.data && (
        <Table head={["Usuário", "Papel", "Saldo", "Status", "Cadastro"]}>
          {users.data.items.map((u) => (
            <tr key={u.id}>
              <td>
                <Link href={`/admin/usuarios/${u.id}`} className="font-medium hover:text-brand-light">
                  {u.profile?.name || "—"}
                </Link>
                <p className="text-xs text-fg-muted">{u.email}</p>
              </td>
              <td>{u.role === "admin" ? <Badge>admin</Badge> : <span className="text-fg-muted">usuário</span>}</td>
              <td>{formatNumber(u.balance ?? 0)}</td>
              <td>{u.is_blocked ? <Badge variant="destructive">Bloqueado</Badge> : <Badge variant="success">Ativo</Badge>}</td>
              <td className="text-fg-muted">{formatDate(u.created_at)}</td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}
