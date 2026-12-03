import type { UserRole } from "./types";

export const ADMIN_ACCESS_ROLES: UserRole[] = [
  "ADMIN",
  "DEPUTY_CHAIRMAN",
  "DIVISION_HEAD",
  "MANAGEMENT_HEAD",
];

export const ADMIN_DASHBOARD_ROLES: UserRole[] = ["ADMIN", "DEPUTY_CHAIRMAN", "DIVISION_HEAD"];

export const roleDashboardPaths: Record<UserRole, string> = {
  ADMIN: "/admin",
  DEPUTY_CHAIRMAN: "/admin",
  DIVISION_HEAD: "/admin",
  MANAGEMENT_HEAD: "/management-head",
  HEAD: "/heads",
  DEPUTY: "/heads",
  USER: "/users",
};

/** Роли уровня подразделения: без управления и отдела */
export const DIVISION_LEVEL_ROLES: UserRole[] = ["DEPUTY_CHAIRMAN", "DIVISION_HEAD"];

/**
 * Руководитель подразделения (или зам председателя) без отдела. Задача, поручённая ему,
 * становится задачей всего подразделения — бэкенд ставит её на все управления.
 */
export function isDivisionLevelUser(user: {
  status: string;
  department_id?: string | number | null;
}) {
  return DIVISION_LEVEL_ROLES.includes(user.status as UserRole) && user.department_id == null;
}

/** Начальник управления без отдела: поручённая ему задача — задача всего его управления */
export function isManagementLevelUser(user: {
  status: string;
  department_id?: string | number | null;
}) {
  return user.status === "MANAGEMENT_HEAD" && user.department_id == null;
}
