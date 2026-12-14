"use client";

import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Checkbox } from "@/shared/ui/checkbox";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/shared/ui/card";
import type { LoginFormData } from "@/entities/user";
import { useLogin } from "@/entities/user";
import { useRouter } from "next/navigation";
import { getApiErrorMessage } from "@/shared/lib/apiError";

/** Ключ localStorage, где при «Запомнить меня» хранятся имя и фамилия (пароль не хранится). */
const REMEMBERED_LOGIN_KEY = "remembered_login";

type RememberedLogin = Pick<LoginFormData, "username" | "last_name">;

function readRememberedLogin(): RememberedLogin | null {
  try {
    const raw = localStorage.getItem(REMEMBERED_LOGIN_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<RememberedLogin>;
    if (typeof parsed.username !== "string" || typeof parsed.last_name !== "string") {
      return null;
    }
    return { username: parsed.username, last_name: parsed.last_name };
  } catch {
    return null;
  }
}

function saveRememberedLogin(values: LoginFormData) {
  try {
    if (values.remember_me) {
      const data: RememberedLogin = {
        username: values.username,
        last_name: values.last_name,
      };
      localStorage.setItem(REMEMBERED_LOGIN_KEY, JSON.stringify(data));
    } else {
      localStorage.removeItem(REMEMBERED_LOGIN_KEY);
    }
  } catch {
    // localStorage недоступен (приватный режим и т.п.) — просто не запоминаем
  }
}

export default function LoginPage() {
  const {
    register,
    handleSubmit,
    control,
    reset,
    formState: { errors },
  } = useForm<LoginFormData>({
    defaultValues: {
      username: "",
      last_name: "",
      password: "",
      remember_me: false,
    },
  });

  const [showPassword, setShowPassword] = useState(false);

  // Подставляем запомненные имя и фамилию (localStorage доступен только на клиенте)
  useEffect(() => {
    const remembered = readRememberedLogin();
    if (remembered) {
      reset({ ...remembered, password: "", remember_me: true });
    }
  }, [reset]);

  const { mutate: login, isPending, isError, error } = useLogin();
  const router = useRouter();
  function onSubmit(values: LoginFormData) {
    login(values, {
      onSuccess: () => {
        saveRememberedLogin(values);
        router.push("/admin");
      },
    });
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-4 dark:bg-slate-950">
      <Card className="w-full max-w-md shadow-lg">
        <CardHeader className="space-y-1 text-center">
          <CardTitle className="text-2xl font-bold tracking-tight">
            Вход в систему
          </CardTitle>
          <CardDescription>
            Введите свои учетные данные для авторизации
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form
            onSubmit={handleSubmit(onSubmit)}
            noValidate
            className="space-y-4"
          >
            {/* Username Field */}
            <div className="space-y-2">
              <Label htmlFor="username">Имя пользователя</Label>
              <Input
                id="username"
                placeholder="johndoe"
                {...register("username", {
                  required: "Имя пользователя обязательно",
                  minLength: {
                    value: 3,
                    message: "Минимум 3 символа",
                  },
                })}
              />
              {errors.username && (
                <p className="text-xs font-medium text-destructive">
                  {errors.username.message}
                </p>
              )}
            </div>

            {/* Last Name Field */}
            <div className="space-y-2">
              <Label htmlFor="last_name">Фамилия</Label>
              <Input
                id="last_name"
                placeholder="Doe"
                {...register("last_name", {
                  required: "Фамилия обязательна",
                  minLength: {
                    value: 2,
                    message: "Минимум 2 символа",
                  },
                })}
              />
              {errors.last_name && (
                <p className="text-xs font-medium text-destructive">
                  {errors.last_name.message}
                </p>
              )}
            </div>

            {/* Password Field */}
            <div className="space-y-2">
              <Label htmlFor="password">Пароль</Label>
              <div className="relative">
                <Input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  placeholder="••••••••"
                  autoComplete="current-password"
                  className="pr-10"
                  {...register("password", {
                    required: "Пароль обязателен",
                    // minLength: {
                    //   value: 6,
                    //   message: "Пароль должен быть не менее 6 символов",
                    // },
                  })}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-r-md text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
                  aria-label={showPassword ? "Скрыть пароль" : "Показать пароль"}
                  aria-pressed={showPassword}
                  title={showPassword ? "Скрыть пароль" : "Показать пароль"}
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" />
                  ) : (
                    <Eye className="h-4 w-4" />
                  )}
                </button>
              </div>
              {errors.password && (
                <p className="text-xs font-medium text-destructive">
                  {errors.password.message}
                </p>
              )}
            </div>

            {/* Remember Me */}
            <div className="flex items-center gap-2">
              <Controller
                control={control}
                name="remember_me"
                render={({ field }) => (
                  <Checkbox
                    id="remember_me"
                    checked={field.value}
                    onCheckedChange={(checked) => field.onChange(checked === true)}
                  />
                )}
              />
              <Label htmlFor="remember_me" className="cursor-pointer font-normal">
                Запомнить меня
              </Label>
            </div>

            {isError && (
              <div
                role="alert"
                className="rounded-md bg-destructive/15 p-3 text-sm text-destructive"
              >
                {getApiErrorMessage(error, "Не удалось войти")}
              </div>
            )}

            {/* Submit Button */}
            <Button
              type="submit"
              className="w-full"
              disabled={isPending}
            >
              {isPending ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Вход...
                </>
              ) : (
                "Войти"
              )}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
