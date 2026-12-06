import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useNavigate } from "react-router-dom";
import { useUserSearch } from "@/api/auth";
import { useServerFlags } from "@/api/meetings";
import { ApiError } from "@/api/client";
import type { Project, UserBrief } from "@/api/types";
import { useCreateProject, useUpdateProject } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { Avatar, Button, Field, Icon, Input, Modal, useToast } from "@/ui";
import { t } from "@/i18n";

// Same limits as the backend (ProjectIn): name 1-80, description <= 500, end not before start.
export const projectSchema = z.object({
  name: z.string().trim().min(1, t.projects.form.errName).max(80, t.projects.form.errName),
  description: z.string().trim().max(500),
  start_date: z.string(),
  end_date: z.string(),
}).refine((v) => !v.start_date || !v.end_date || v.start_date <= v.end_date, { path: ["end_date"], message: t.projects.form.errDates });
type Form = z.infer<typeof projectSchema>;

/** v2 "New project" / "Project settings" modal. New: name, description, dates, members. Settings: also archive. */
export function ProjectForm({ project, onClose }: { project?: Project; onClose: () => void }) {
  const edit = !!project;
  const me = useUser();
  const nav = useNavigate();
  const toast = useToast();
  const create = useCreateProject();
  const update = useUpdateProject(project?.project_id ?? 0);
  const [members, setMembers] = useState<UserBrief[]>([]);
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const search = useUserSearch(q);
  const { privateDirectory } = useServerFlags();
  const results = (search.data ?? []).filter((u) => u.user_id !== me.user_id && !members.some((p) => p.user_id === u.user_id));
  const { register, handleSubmit, formState: { errors } } = useForm<Form>({
    resolver: zodResolver(projectSchema),
    defaultValues: {
      name: project?.name ?? "", description: project?.description ?? "",
      start_date: project?.start_date ?? (edit ? "" : new Date().toLocaleDateString("sv-SE")), end_date: project?.end_date ?? "",
    },
  });
  const fail = (e: unknown) => setErr(e instanceof ApiError ? e.message : t.common.networkError);
  const body = (v: Form) => ({ name: v.name, description: v.description || null, start_date: v.start_date || null, end_date: v.end_date || null });
  const save = handleSubmit((v) => {
    setErr(null);
    if (edit) update.mutate(body(v), { onSuccess: () => { toast(t.projects.form.saved); onClose(); }, onError: fail });
    else create.mutate({ ...body(v), member_ids: members.map((m) => m.user_id) }, {
      onSuccess: (p) => { toast(t.projects.form.created); onClose(); nav(`/projects/${p.project_id}`); },
      onError: fail,
    });
  });
  const archive = () => update.mutate({ archived: !project!.archived }, {
    onSuccess: () => { toast(project!.archived ? t.projects.form.unarchivedToast : t.projects.form.archivedToast); onClose(); },
    onError: fail,
  });
  return (
    <Modal open onOpenChange={(o) => !o && onClose()}
      title={edit ? t.projects.form.editTitle : t.projects.form.newTitle}
      description={edit ? t.projects.form.editSub : t.projects.form.newSub}
      footer={<>
        {edit && <Button variant="outline" style={{ marginRight: "auto" }} onClick={archive} disabled={update.isPending}>
          {project!.archived ? t.projects.form.unarchive : t.projects.form.archive}
        </Button>}
        <Button variant="outline" onClick={onClose}>{t.common.cancel}</Button>
        <Button busy={create.isPending || update.isPending} onClick={save}>{edit ? t.projects.form.save : t.projects.form.create}</Button>
      </>}>
      <form noValidate onSubmit={save} style={{ display: "contents" }}>
        <Field label={<>{t.projects.form.name} <span className="req">*</span></>} htmlFor="pName" error={errors.name?.message}>
          <Input id="pName" placeholder={t.projects.form.namePh} maxLength={80} {...register("name")} />
        </Field>
        <Field label={t.projects.form.desc} optional={t.tm.optional} htmlFor="pDesc" error={errors.description?.message}>
          <Input id="pDesc" maxLength={500} {...register("description")} />
        </Field>
        <div className="grid2">
          <Field label={t.projects.form.start} htmlFor="pStart"><Input id="pStart" type="date" {...register("start_date")} /></Field>
          <Field label={t.projects.form.end} optional={t.tm.optional} htmlFor="pEnd" error={errors.end_date?.message}>
            <Input id="pEnd" type="date" {...register("end_date")} />
          </Field>
        </div>
        {!edit && (
          <div className="field">
            <span className="field-label">{t.projects.form.members}</span>
            <Input aria-label={t.newMeeting.peopleSearch} placeholder={t.newMeeting.peopleSearch} value={q} onChange={(e) => setQ(e.target.value)}
                   onKeyDown={(e) => e.key === "Enter" && e.preventDefault()} />
            {privateDirectory && <span className="hint">{t.newMeeting.peopleExact}</span>}
            {results.length > 0 && (
              <div className="people-results">
                {results.map((u) => (
                  <button key={u.user_id} type="button" onClick={() => { setMembers([...members, u]); setQ(""); }}>
                    <Avatar name={u.display_name} id={u.user_id} src={u.avatar_url} />
                    <span className="flex-1"><b>{u.display_name}</b> <small>{u.full_name} · {u.email}</small></span>
                  </button>
                ))}
              </div>
            )}
            <div className="chips">
              <span className="person-chip"><Avatar name={me.display_name} id={me.user_id} src={me.avatar_url} size={24} /> {me.display_name} <span className="hint">· {t.projects.form.you}</span></span>
              {members.map((p) => (
                <span key={p.user_id} className="person-chip">
                  <Avatar name={p.display_name} id={p.user_id} src={p.avatar_url} size={24} /> {p.display_name}
                  <button type="button" className="x" aria-label={t.newMeeting.removePerson(p.display_name)} onClick={() => setMembers(members.filter((x) => x.user_id !== p.user_id))}>
                    <Icon name="x" size={10} />
                  </button>
                </span>
              ))}
            </div>
          </div>
        )}
        {err && <p className="err-text" role="alert">{err}</p>}
      </form>
    </Modal>
  );
}
