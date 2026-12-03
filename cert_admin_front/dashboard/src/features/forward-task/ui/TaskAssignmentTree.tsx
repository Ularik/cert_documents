"use client";

import { useMemo } from "react";
import { GitBranch, CornerDownRight } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/card";
import { Skeleton } from "@/shared/ui/skeleton";
import { useTaskAssignments } from "@/entities/task";
import type { TaskAssignmentNodeType } from "@/entities/task";

const ROLE_LABELS: Record<string, string> = {
  ADMIN: "Администратор",
  DEPUTY_CHAIRMAN: "Зам председателя",
  DIVISION_HEAD: "Руководитель подразделения",
  MANAGEMENT_HEAD: "Начальник управления",
  HEAD: "Начальник отдела",
  DEPUTY: "Заместитель",
  USER: "Сотрудник",
};

type TreeNode = TaskAssignmentNodeType & { children: TreeNode[] };

type Props = {
  taskId: string;
  tasksPath?: string;
  authorName: string;
};

function formatDate(value: string) {
  return new Date(value).toLocaleString("ru-RU", {
    timeZone: "Asia/Bishkek",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
}

function buildTree(nodes: TaskAssignmentNodeType[]): TreeNode[] {
  const byId = new Map<number, TreeNode>(nodes.map((n) => [n.id, { ...n, children: [] }]));
  const roots: TreeNode[] = [];
  byId.forEach((node) => {
    const parent = node.parent_id != null ? byId.get(node.parent_id) : undefined;
    if (parent) parent.children.push(node);
    else roots.push(node);
  });
  return roots;
}

function Node({ node }: { node: TreeNode }) {
  const to = node.to_user;
  return (
    <li className="space-y-1.5">
      <div className="flex items-start gap-1.5">
        <CornerDownRight className="h-3.5 w-3.5 mt-0.5 text-zinc-300 shrink-0" />
        <div className="min-w-0">
          <p className={node.is_active ? "font-medium text-zinc-800" : "font-medium text-zinc-400 line-through"}>
            {to?.full_name ?? "Удалённый сотрудник"}
          </p>
          <p className="text-[11px] text-zinc-500">
            {to ? ROLE_LABELS[to.status] ?? to.status : ""}
            {to?.department_title ? ` · ${to.department_title}` : ""}
          </p>
          <p className="text-[11px] text-zinc-400">
            от {node.from_user?.full_name ?? "—"}, {formatDate(node.created_at)}
            {!node.is_active && " · снят с задачи"}
          </p>
          {node.comment && (
            <p className="mt-1 rounded bg-zinc-100 px-2 py-1 text-[11px] text-zinc-600">{node.comment}</p>
          )}
        </div>
      </div>
      {node.children.length > 0 && (
        <ul className="ml-3 border-l border-zinc-200 pl-2 space-y-2">
          {node.children.map((child) => (
            <Node key={child.id} node={child} />
          ))}
        </ul>
      )}
    </li>
  );
}

/** Дерево переназначений: от автора задачи вниз по цепочке передач. */
export function TaskAssignmentTree({ taskId, tasksPath = "/tasks", authorName }: Props) {
  const { data = [], isLoading } = useTaskAssignments(taskId, tasksPath);
  const tree = useMemo(() => buildTree(data), [data]);

  return (
    <Card className="border-zinc-200 shadow-xs">
      <CardHeader className="pb-3 border-b border-zinc-100">
        <CardTitle className="text-sm font-semibold flex items-center gap-2">
          <GitBranch className="h-4 w-4 text-zinc-500" />
          Цепочка поручения
        </CardTitle>
      </CardHeader>
      <CardContent className="p-4 text-xs">
        {isLoading ? (
          <Skeleton className="h-16 w-full bg-zinc-200" />
        ) : (
          <div className="space-y-2">
            <p className="font-medium text-zinc-800">
              {authorName} <span className="font-normal text-zinc-400">— автор</span>
            </p>
            {tree.length === 0 ? (
              <p className="text-zinc-400">Задачу ещё никому не передавали.</p>
            ) : (
              <ul className="ml-1 space-y-2">
                {tree.map((node) => (
                  <Node key={node.id} node={node} />
                ))}
              </ul>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
