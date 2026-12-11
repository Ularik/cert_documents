"use client";

import { useState, useEffect, useMemo } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useForm } from "react-hook-form";

import { Card, CardContent } from "@/shared/ui/card";
import { buttonVariants, Button } from "@/shared/ui/button";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/shared/ui/alert-dialog";
import {
  Calendar,
  Clock,
  ArrowLeft,
  Lock,
  Trash2,
  Loader2,
  Pencil,
  X,
  Check,
  MessageSquarePlus,
  UserPlus,
} from "lucide-react";

import { TaskMainInfo } from "@/features/update-task";
import { TaskExecutors } from "@/features/update-task";
import { isDivisionLevelUser, isManagementLevelUser, useUsers } from "@/entities/user";
import { useDepartments } from "@/entities/department";
import { Replies as TaskReplies } from "@/features/reply-list";
import type { UserType } from "@/entities/user";
import type { DocumentLiteType } from "@/entities/document";
import { formatTaskDeadline, TaskType, TaskUpdateType } from "@/entities/task";
import { TaskStatusSelect } from "@/features/change-task-status";
import { ForwardTaskButton, TaskAssignmentTree } from "@/features/forward-task";
import type { TaskFormInputs } from "@/entities/task";

interface TaskDetailPageProps {
  task: TaskType;
  user: UserType;
  updateTaskFunc: (data: TaskUpdateType) => void;
  deleteTaskFunc: () => void;
  isUpdating?: boolean;
  isDeleting?: boolean;
  replyBasePath?: string;
  documentDownloadBasePath?: string;
  /** Назначение исполнителей из своего отдела (начальник отдела), без правки задачи */
  assignExecutorsFunc?: (executorIds: string[]) => Promise<unknown>;
  isAssigning?: boolean;
  /** "/tasks" или "/management-head/tasks": для переназначения и цепочки поручения */
  tasksPath?: string;
}

// чем выше число, тем выше роль (как ROLE_RANK на бэкенде)
const ROLE_RANK: Record<string, number> = {
  ADMIN: 60,
  DEPUTY_CHAIRMAN: 55,
  DIVISION_HEAD: 50,
  MANAGEMENT_HEAD: 40,
  HEAD: 30,
  DEPUTY: 20,
  USER: 10,
};

function parseTaskDeadline(deadline: Date | null) {
  if (!deadline) return null;

  const parsed = new Date(deadline);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export default function TaskDetail({
  task,
  user,
  updateTaskFunc,
  deleteTaskFunc,
  isUpdating = false,
  isDeleting = false,
  replyBasePath = "/heads/tasks",
  documentDownloadBasePath = "/api/tasks/task-documents",
  assignExecutorsFunc,
  isAssigning = false,
  tasksPath = "/tasks",
}: TaskDetailPageProps) {
  const router = useRouter();

  const [isEditing, setIsEditing] = useState(false);
  const [isAssignMode, setIsAssignMode] = useState(false);
  const [existingFiles, setExistingFiles] = useState<DocumentLiteType[]>([]);
  const [newFiles, setNewFiles] = useState<File[]>([]);

  const userDeptId = user?.department_id ? String(user.department_id) : null;
  // Фильтр по своему отделу — только для ролей уровня отдела. Начальник управления
  // (в том числе начальник отдела в режиме заместителя) выбирает из всего управления.
  const isDepartmentScoped =
    user?.status === "HEAD" || user?.status === "DEPUTY" || user?.status === "USER";
  const { data: allUsers = [] } = useUsers(
    isDepartmentScoped ? user?.department_id ?? undefined : undefined,
  );
  const { data: departments = [] } = useDepartments();

  // Исполнителей можно выбирать только из отделов задачи (для задач отделам),
  // иначе — из отделов управлений задачи
  const users = useMemo(() => {
    const taskDepartmentIds = (task.departments || []).map((d) => String(d.id));
    const taskManagementIds = (task.managements || []).map((m) => String(m.id));
    const allowedDepartmentIds =
      task.target_type === "DEPARTMENTS" && taskDepartmentIds.length > 0
        ? taskDepartmentIds
        : departments
            .filter((d) => taskManagementIds.includes(String(d.management_id)))
            .map((d) => String(d.id));
    // руководителя подразделения может назначить руководство — задача станет общей для подразделения
    const isTopLevel = ["ADMIN", "DEPUTY_CHAIRMAN", "DIVISION_HEAD"].includes(user?.status);
    const executorIds = new Set((task.executors || []).map((e) => String(e.id)));
    return allUsers.filter(
      (u) =>
        // деактивированных не предлагаем, но уже назначенные остаются в списке
        (!u.is_deactivated || executorIds.has(String(u.id))) &&
        ((isTopLevel && isDivisionLevelUser(u)) ||
        // начальник управления задачи: задача станет задачей всего его управления
        ((isTopLevel || user?.status === "MANAGEMENT_HEAD") &&
          isManagementLevelUser(u) &&
          taskManagementIds.includes(String(u.management_id))) ||
        allowedDepartmentIds.includes(String(u.department_id))),
    );
  }, [allUsers, departments, task, user?.status]);

  // Права на изменение вычисляет бэкенд: автор или вышестоящий в своей зоне. Общие задачи
  // управлений/отделов, кроме автора, меняют только админы и начальник управления.
  const canEdit = Boolean(task.can_edit);
  const canDelete = canEdit;

  // переназначить можно нижестоящим из своей зоны и в пределах адресатов задачи;
  // окончательно правила проверяет бэкенд
  const forwardCandidates = useMemo(() => {
    const myRank = ROLE_RANK[user?.status] ?? 0;
    const executorIds = new Set((task.executors || []).map((e) => String(e.id)));
    const taskDepartmentIds = (task.departments || []).map((d) => String(d.id));
    return users.filter(
      (u) =>
        String(u.id) !== String(user?.id) &&
        !executorIds.has(String(u.id)) &&
        !u.is_deactivated &&
        (ROLE_RANK[u.status] ?? 0) < myRank &&
        (isDivisionLevelUser(u) ||
          isManagementLevelUser(u) ||
          taskDepartmentIds.length === 0 ||
          taskDepartmentIds.includes(String(u.department_id))),
    );
  }, [users, task, user]);
  const canForward = Boolean(task.can_forward);
  // если задачу можно править целиком, исполнители меняются в обычном редактировании
  const canAssign = !canEdit && Boolean(task.can_assign_executors) && Boolean(assignExecutorsFunc);

  // в режиме назначения выбираются только сотрудники своего отдела;
  // исполнителей других отделов бэкенд сохраняет сам
  const ownDepartmentExecutorIds = () =>
    (task.executors || [])
      .filter((e) => userDeptId != null && String(e.department_id) === userDeptId)
      .map((e) => String(e.id));

  const startAssign = () => {
    form.setValue("executor_ids", ownDepartmentExecutorIds());
    setIsAssignMode(true);
  };

  const cancelAssign = () => {
    form.setValue("executor_ids", task.executors?.map((e) => String(e.id)) || []);
    setIsAssignMode(false);
  };

  const saveAssign = async () => {
    if (!assignExecutorsFunc) return;
    try {
      await assignExecutorsFunc(form.getValues("executor_ids"));
      setIsAssignMode(false);
    } catch (error) {
      console.error("Ошибка назначения исполнителей:", error);
    }
  };

  const canReply = useMemo(() => {
    if (task.executors?.some((executor) => String(executor.id) === String(user.id))) {
      return true;
    }
    const taskDepartments = task.departments || [];
    if (taskDepartments.length > 0) {
      return taskDepartments.some((dep) => String(dep.id) === userDeptId);
    }
    // задача поручена управлениям целиком — отвечать могут их сотрудники
    if (user.management_id != null) {
      return (task.managements || []).some(
        (management) => String(management.id) === String(user.management_id),
      );
    }
    return userDeptId != null;
  }, [task, user, userDeptId]);

  const form = useForm<TaskFormInputs>({
    defaultValues: {
      title: "",
      description: "",
      deadlines: null,
      note: "",
      management_ids: [],
      departments_ids: [],
      executor_ids: [],
    },
  });

  const selectedExecutors = form.watch("executor_ids") || [];

  useEffect(() => {
    if (task) {
      form.reset({
        title: task.title || "",
        description: task.description || "",
        note: task.note || "",
        deadlines: parseTaskDeadline(task.deadlines),
        management_ids: task.managements?.map((m) => String(m.id)) || [],
        departments_ids: task.departments?.map((d) => String(d.id)) || [],
        executor_ids: task.executors?.map((e) => String(e.id)) || [],
      });
      setExistingFiles(task.attachments || []);
      setNewFiles([]);
    }
  }, [task, form]);

  const handleCancel = () => {
    if (task) {
      form.reset({
        title: task.title || "",
        description: task.description || "",
        note: task.note || "",
        deadlines: parseTaskDeadline(task.deadlines),
        management_ids: task.managements?.map((m) => String(m.id)) || [],
        departments_ids: task.departments?.map((d) => String(d.id)) || [],
        executor_ids: task.executors?.map((e) => String(e.id)) || [],
      });
      setExistingFiles(task.attachments || []);
      setNewFiles([]);
    }
    setIsEditing(false);
  };

  const onSubmit = async (data: TaskFormInputs) => {
    if (!canEdit) return;

    // управления передаём только для задач без отделов и исполнителей:
    // иначе бэкенд выводит их из отделов сам
    const targetsManagementsOnly =
      data.departments_ids.length === 0 && data.executor_ids.length === 0;
    const fullData: TaskUpdateType = {
      ...data,
      management_ids: targetsManagementsOnly ? data.management_ids : [],
      // отделы исполнителей бэкенд выводит сам, иначе старые отделы задачи отклонят новых исполнителей
      departments_ids:
        data.executor_ids.length > 0 && task.target_type === "EXECUTORS"
          ? []
          : data.departments_ids,
      attachments: newFiles,
      old_attachments_ids: existingFiles.map((f) => f.id),
    };
    try {
      updateTaskFunc(fullData);
      setIsEditing(false);
    } catch (error) {
      console.error("Ошибка обновления:", error);
    }
  };

  const formatDate = (date: Date | string) => {
    return new Date(date).toLocaleString("ru-RU", {
      timeZone: "Asia/Bishkek",
      day: "2-digit",
      month: "long",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    });
  };

  const lockedReason = canAssign
    ? "Изменять задачу может только автор, но вы можете назначить исполнителей из своего отдела."
    : task.target_type === "EXECUTORS"
      ? "Вы не можете редактировать эту задачу: она поручена сотрудникам другим лицом или за пределами вашей зоны."
      : "Задача поручена управлениям или отделам целиком — изменять её может автор или вышестоящий руководитель.";

  return (
    <form
      onSubmit={form.handleSubmit(onSubmit)}
      className="p-6 max-w-7xl mx-auto space-y-6"
    >
      {!canEdit && (
        <div className="p-3 bg-amber-50 border border-amber-200 rounded-md text-xs text-amber-800 flex items-center gap-2">
          <Lock className="h-4 w-4 text-amber-600 shrink-0" />
          {lockedReason}
        </div>
      )}

      {/* Встроенная Шапка (TaskHeader) */}
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => router.back()}
          className="text-zinc-600 hover:text-zinc-900"
        >
          <ArrowLeft className="h-4 w-4 mr-2" />К списку задач
        </Button>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="flex items-center gap-2 text-xs text-zinc-500">
            <span>Статус:</span>
            <TaskStatusSelect
              taskId={String(task.id)}
              status={task.status}
              canChange={Boolean(task.can_change_status)}
              className="h-8 text-xs"
            />
          </div>

          {canAssign &&
            (!isAssignMode ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={startAssign}
                className="text-zinc-700 border-zinc-300"
              >
                <UserPlus className="h-4 w-4 mr-2" />
                Назначить исполнителей
              </Button>
            ) : (
              <>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={cancelAssign}
                  disabled={isAssigning}
                >
                  <X className="h-4 w-4 mr-2" />
                  Отмена
                </Button>
                <Button
                  type="button"
                  size="sm"
                  onClick={saveAssign}
                  disabled={isAssigning}
                  className="bg-zinc-900 text-white hover:bg-zinc-800"
                >
                  {isAssigning ? (
                    <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  ) : (
                    <Check className="h-4 w-4 mr-2" />
                  )}
                  Сохранить исполнителей
                </Button>
              </>
            ))}

          {canForward && !isEditing && !isAssignMode && (
            <ForwardTaskButton
              taskId={String(task.id)}
              tasksPath={tasksPath}
              candidates={forwardCandidates}
            />
          )}

          {/* Кнопка создания ответа доступна всегда, когда форма не в режиме редактирования */}
          {!isEditing && !isAssignMode && canReply && (
            <Link
              href={`${replyBasePath}/${task.id}/reply/new`}
              className={buttonVariants({
                variant: "default",
                size: "sm",
                className: "bg-zinc-900 text-white hover:bg-zinc-800",
              })}
            >
              <MessageSquarePlus className="h-4 w-4 mr-2" />
              Отправить ответ
            </Link>
          )}

          {canEdit && (
            <>
              {!isEditing ? (
                <>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setIsEditing(true)}
                    className="text-zinc-700 border-zinc-300"
                  >
                    <Pencil className="h-4 w-4 mr-2" />
                    Редактировать
                  </Button>

                  {canDelete && (
                    <AlertDialog>
                      <AlertDialogTrigger
                        className={buttonVariants({
                          variant: "outline",
                          size: "sm",
                          className:
                            "text-red-600 border-red-200 hover:bg-red-50 hover:text-red-700",
                        })}
                      >
                        <Trash2 className="h-4 w-4 mr-2" />
                        Удалить
                      </AlertDialogTrigger>

                      <AlertDialogContent>
                        <AlertDialogHeader>
                          <AlertDialogTitle>Удалить задачу?</AlertDialogTitle>
                          <AlertDialogDescription>
                            Это действие нельзя отменить. Задача будет
                            безвозвратно удалена из системы.
                          </AlertDialogDescription>
                        </AlertDialogHeader>
                        <AlertDialogFooter>
                          <AlertDialogCancel>Отмена</AlertDialogCancel>
                          <AlertDialogAction
                            onClick={() => deleteTaskFunc()}
                            disabled={isDeleting}
                            className="bg-red-600 hover:bg-red-700 text-white"
                          >
                            {isDeleting && (
                              <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                            )}
                            Удалить
                          </AlertDialogAction>
                        </AlertDialogFooter>
                      </AlertDialogContent>
                    </AlertDialog>
                  )}
                </>
              ) : (
                <>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={handleCancel}
                    disabled={isUpdating}
                  >
                    <X className="h-4 w-4 mr-2" />
                    Отмена
                  </Button>
                  <Button
                    type="submit"
                    size="sm"
                    disabled={isUpdating}
                    className="bg-zinc-900 text-white hover:bg-zinc-800"
                  >
                    {isUpdating ? (
                      <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                    ) : (
                      <Check className="h-4 w-4 mr-2" />
                    )}
                    Сохранить
                  </Button>
                </>
              )}
            </>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          <TaskMainInfo
            task={task}
            documentDownloadBasePath={documentDownloadBasePath}
            isEditing={isEditing && canEdit}
            form={form}
            existingFiles={existingFiles}
            newFiles={newFiles}
            onRemoveExistingFile={(fId) =>
              setExistingFiles((prev) => prev.filter((f) => f.id !== fId))
            }
            onRemoveNewFile={(idx) =>
              setNewFiles((prev) => prev.filter((_, i) => i !== idx))
            }
            onFileChange={(e) =>
              e.target.files &&
              setNewFiles((prev) => [...prev, ...Array.from(e.target.files!)])
            }
          />

          {/* Ответы на задачу */}
          <TaskReplies taskId={task.id} />
        </div>

        <div className="space-y-6">
          <TaskExecutors
            isEditing={(isEditing && canEdit) || (isAssignMode && canAssign)}
            executors={task.executors || []}
            form={form}
            allUsers={users}
            selectedExecutors={selectedExecutors}
          />

          <TaskAssignmentTree
            taskId={String(task.id)}
            tasksPath={tasksPath}
            authorName={task.author ? `${task.author.last_name} ${task.author.username}` : "Автор удалён"}
          />

          <Card className="border-zinc-200 shadow-xs bg-zinc-50/50">
            <CardContent className="p-4 space-y-3 text-xs text-zinc-600">
              <div>
                <span className="text-zinc-400 block mb-1">Автор задачи</span>
                <p className="font-medium text-zinc-800">
                  {task.author
                    ? `${task.author.username} ${task.author.last_name}`
                    : "Автор удалён"}
                </p>
              </div>

              <div className="border-t border-zinc-200 pt-3 space-y-2">
                <div className="flex items-center gap-2">
                  <Calendar className="h-3.5 w-3.5 text-zinc-400" />
                  <span>Создана:</span>
                  <span className="font-medium text-zinc-800 ml-auto">
                    {formatDate(task.created_at)}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <Clock className="h-3.5 w-3.5 text-zinc-400" />
                  <span>Обновлена:</span>
                  <span className="font-medium text-zinc-800 ml-auto">
                    {formatDate(task.updated_at)}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <Calendar className="h-3.5 w-3.5 text-zinc-400" />
                  <span>Срок:</span>
                  <span className="font-medium text-zinc-800 ml-auto">
                    {formatTaskDeadline(task.deadlines)}
                  </span>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </form>
  );
}
