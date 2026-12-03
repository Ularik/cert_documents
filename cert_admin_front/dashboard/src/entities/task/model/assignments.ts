import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getTaskAssignments, postForwardTask } from "../api/assignments";

export const useTaskAssignments = (id: string, tasksPath = "/tasks") => {
  return useQuery({
    queryKey: ["task-assignments", tasksPath, id],
    queryFn: () => getTaskAssignments(id, tasksPath),
  });
};

export const useForwardTask = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: postForwardTask,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["tasks"] });
      queryClient.invalidateQueries({ queryKey: ["task"] });
      queryClient.invalidateQueries({ queryKey: ["task-assignments"] });
    },
  });
};
