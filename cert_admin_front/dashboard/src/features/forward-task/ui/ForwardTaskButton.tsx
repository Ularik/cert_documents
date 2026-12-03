"use client";

import { useState } from "react";
import { Forward, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/shared/ui/button";
import { Checkbox } from "@/shared/ui/checkbox";
import { Label } from "@/shared/ui/label";
import { Textarea } from "@/shared/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/shared/ui/dialog";
import { useForwardTask } from "@/entities/task";
import type { UserWithDepartment } from "@/entities/user";

type Props = {
  taskId: string;
  tasksPath?: string;
  /** Кому можно передать: нижестоящие в зоне пользователя и в пределах адресатов задачи */
  candidates: UserWithDepartment[];
};

function errorMessage(error: unknown) {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === "string" ? detail : "Не удалось передать задачу";
}

/** Переназначение задачи нижестоящим сотрудникам с комментарием. */
export function ForwardTaskButton({ taskId, tasksPath = "/tasks", candidates }: Props) {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [comment, setComment] = useState("");
  const forward = useForwardTask();

  const toggle = (id: string) =>
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const submit = async () => {
    try {
      await forward.mutateAsync({ id: taskId, tasksPath, data: { executor_ids: selected, comment } });
      toast.success("Задача передана");
      setOpen(false);
    } catch (error) {
      toast.error(errorMessage(error));
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setSelected([]);
          setComment("");
        }
      }}
    >
      <DialogTrigger
        render={<Button type="button" variant="outline" size="sm" className="text-zinc-700 border-zinc-300" />}
      >
        <Forward className="h-4 w-4 mr-2" />
        Переназначить
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Переназначить задачу</DialogTitle>
          <DialogDescription>
            Выбранные сотрудники станут исполнителями. Вы остаётесь в цепочке поручения,
            а передача сохранится в истории задачи.
          </DialogDescription>
        </DialogHeader>

        <div className="max-h-64 overflow-y-auto space-y-1 rounded-md border border-zinc-200 p-2">
          {candidates.length === 0 ? (
            <p className="p-2 text-xs text-zinc-500">Нет сотрудников, которым можно передать задачу.</p>
          ) : (
            candidates.map((u) => {
              const id = String(u.id);
              return (
                <label
                  key={id}
                  className="flex items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-zinc-50 cursor-pointer"
                >
                  <Checkbox checked={selected.includes(id)} onCheckedChange={() => toggle(id)} />
                  <span className="font-medium text-zinc-800">
                    {u.last_name} {u.username}
                  </span>
                  {u.department_title && (
                    <span className="ml-auto text-xs text-zinc-400">{u.department_title}</span>
                  )}
                </label>
              );
            })
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="forward-comment">Комментарий (необязательно)</Label>
          <Textarea
            id="forward-comment"
            value={comment}
            maxLength={1000}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Например: подготовьте ответ до пятницы"
          />
        </div>

        <DialogFooter>
          <Button
            type="button"
            onClick={submit}
            disabled={selected.length === 0 || forward.isPending}
            className="bg-zinc-900 text-white hover:bg-zinc-800"
          >
            {forward.isPending ? (
              <Loader2 className="h-4 w-4 mr-2 animate-spin" />
            ) : (
              <Forward className="h-4 w-4 mr-2" />
            )}
            Передать
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
