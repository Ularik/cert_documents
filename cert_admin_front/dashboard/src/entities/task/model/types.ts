import { DepartmentLiteType } from "@/entities/department/@x/task";
import { DocumentLiteType } from "@/entities/document/@x/task";
import { UserType } from "@/entities/user/@x/task";

export type TasksStatus = "NEW" | "PROGRESS" | "DONE";


export interface TaskStatusUpdateType {
  status: TasksStatus;
}


export type TaskTargetType = "MANAGEMENTS" | "DEPARTMENTS" | "EXECUTORS";

export interface TaskManagementType {
  id: number;
  title: string;
}

export interface TaskCreateType {
  title: string;
  description?: string | null;
  deadlines: Date | null;
  note?: string | null;
  management_ids: string[];
  departments_ids: string[];
  executor_ids: string[];
  attachments: File[];
}

export interface TaskUpdateType {
  title: string;
  description?: string | null;
  deadlines: Date | null;
  note?: string | null;
  management_ids: string[];
  departments_ids: string[];
  executor_ids: string[];
  attachments: File[];
  old_attachments_ids: string[];
}

export interface TaskFormInputs {
  title: string;
  description: string;
  deadlines: Date | null;
  note: string | null;
  management_ids: string[];
  departments_ids: string[];
  executor_ids: string[];
}


export interface TaskType {
  id: string;
  target_type: TaskTargetType;
  can_edit: boolean;
  /** Может ли текущий пользователь менять статус (исполнитель, его отдел/управление, админ) */
  can_change_status?: boolean;
  /** Начальник отдела может назначить исполнителей из своего отдела, не меняя задачу */
  can_assign_executors?: boolean;
  /** Может передать (переназначить) задачу нижестоящим */
  can_forward?: boolean;
  status: TasksStatus;
  author_id: string | null;
  author: UserType | null;
  title: string;
  description: string | null;
  deadlines: Date | null;
  note: string | null;
  managements: TaskManagementType[];
  departments: DepartmentLiteType[];
  executors: UserType[];
  attachments: DocumentLiteType[];
  created_at: Date;
  updated_at: Date;
}

export interface TasksApiResponseType {
  total: number;
  items: TaskType[];
}
/** Краткая задача для календаря на главной панели */
export interface TaskCalendarItemType {
  id: number;
  title: string;
  status: TasksStatus;
  deadlines: string;
  is_expired: boolean | null;
  can_change_status?: boolean;
}

export interface TaskCalendarParams {
  /** ISO-строка начала периода (включительно) */
  deadline_from: string;
  /** ISO-строка конца периода (не включительно) */
  deadline_to: string;
  department_id?: string;
  management_id?: string;
  executor_id?: string;
}

/** Участник передачи задачи */
export interface TaskAssignmentUserType {
  id: number;
  full_name: string;
  status: string;
  department_title: string | null;
}

/** Передача задачи «кто → кому»; дерево строится по parent_id */
export interface TaskAssignmentNodeType {
  id: number;
  parent_id: number | null;
  from_user: TaskAssignmentUserType | null;
  to_user: TaskAssignmentUserType | null;
  comment: string | null;
  created_at: string;
  /** Получатель всё ещё исполнитель задачи */
  is_active: boolean;
}

export interface TaskForwardType {
  executor_ids: string[];
  comment?: string | null;
}
