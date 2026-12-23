/**
 * Who the caller is and where they are, for server components.
 *
 * One read of `/auth/me`, the workspaces and each workspace's projects per
 * request, deduplicated with React's `cache()` so the layout and the page do
 * not each fetch it. Roles here only decide which controls are shown; the
 * API checks every action again.
 *
 * Projects are how the API groups bots. The interface does not show them: it
 * lists the bots of every project the caller can see, and connects a new bot
 * to the first one they may edit.
 */

import "server-only";

import { cache } from "react";

import { api } from "./client";
import { sessionHeaders } from "./server";
import type { Me, ProjectRead, Role } from "./types";

export interface ProjectInContext extends ProjectRead {
  role: Role;
}

export interface Context {
  auth: Record<string, string>;
  me: Me;
  projects: ProjectInContext[];
}

export const loadContext = cache(async (): Promise<Context> => {
  const auth = await sessionHeaders();
  const [me, workspaces] = await Promise.all([
    api.me({ cache: "no-store", headers: auth }),
    api.workspaces({ cache: "no-store", headers: auth }),
  ]);
  const perWorkspace = await Promise.all(
    workspaces.map((workspace) =>
      api
        .projects(workspace.id, { cache: "no-store", headers: auth })
        .then((projects) =>
          projects.map((project) => ({ ...project, role: workspace.role })),
        ),
    ),
  );
  return { auth, me, projects: perWorkspace.flat() };
});

/** Mirrors backend/app/auth/permissions.py: a viewer reads, everyone else edits. */
export function canEdit(project: ProjectInContext | undefined): boolean {
  return project !== undefined && project.role !== "viewer";
}

/** Mirrors the same file: removing something needs an admin or the owner. */
export function canDelete(project: ProjectInContext | undefined): boolean {
  return project !== undefined && (project.role === "admin" || project.role === "owner");
}
