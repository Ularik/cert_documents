import axiosApi from "@/shared/api/axiosApi";
import type { TaskAssignmentNodeType, TaskForwardType, TaskType } from "../model/types";

/** tasksPath: "/tasks" или "/management-head/tasks" — зависит от роли */
export async function getTaskAssignments(
  id: string,
  tasksPath = "/tasks",
): Promise<TaskAssignmentNodeType[]> {
  const res = await axiosApi.get(`${tasksPath}/${id}/assignments`);
  return res.data;
}

/** Передать задачу нижестоящим: они становятся исполнителями, передача попадает в историю */
export async function postForwardTask({
  id,
  data,
  tasksPath = "/tasks",
}: {
  id: string;
  data: TaskForwardType;
  tasksPath?: string;
}): Promise<TaskType> {
  const res = await axiosApi.post(`${tasksPath}/${id}/forward`, {
    executor_ids: data.executor_ids.map(Number),
    comment: data.comment?.trim() || null,
  });
  return res.data;
}
