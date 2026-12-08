"use client";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient, type InfiniteData } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Category, Comment, FeedFilter, FeedPage, Page, Post, PublicProfile, PublishIn, ReportReason } from "@/lib/types";

const PAGE = 12;

export function useCategories() {
  return useQuery({ queryKey: ["community", "categories"], queryFn: () => api<Category[]>("/community/categories"), staleTime: 300_000 });
}

export function useFeed(filter: FeedFilter) {
  return useInfiniteQuery({
    queryKey: ["community", "feed", filter],
    queryFn: ({ pageParam }) => api<FeedPage>("/community/feed", { query: { filter, limit: PAGE, offset: pageParam } }),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
  });
}

export function useProfilePosts(username: string) {
  return useInfiniteQuery({
    queryKey: ["community", "profile-posts", username],
    queryFn: ({ pageParam }) => api<FeedPage>(`/community/profiles/${username}/posts`, { query: { limit: PAGE, offset: pageParam } }),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
    enabled: !!username,
  });
}

export function usePost(id: string | undefined) {
  return useQuery({ queryKey: ["community", "post", id], queryFn: () => api<Post>(`/community/posts/${id}`), enabled: !!id });
}

export function useMyPosts(projectId?: string) {
  return useQuery({
    queryKey: ["community", "mine", projectId ?? "all"],
    queryFn: () => api<{ items: Post[] }>("/community/posts/mine", { query: { project_id: projectId } }),
  });
}

export function useProfile(username: string) {
  return useQuery({
    queryKey: ["community", "profile", username],
    queryFn: () => api<PublicProfile>(`/community/profiles/${username}`),
    enabled: !!username,
  });
}

/** Atualiza um post em todos os caches (feed, perfil, detalhe) sem refetch. */
function usePatchPost() {
  const qc = useQueryClient();
  return (id: string, patch: Partial<Post>) => {
    const apply = (p: Post) => (p.id === id ? { ...p, ...patch } : p);
    qc.setQueriesData<InfiniteData<FeedPage>>({ queryKey: ["community", "feed"] }, (d) =>
      d ? { ...d, pages: d.pages.map((pg) => ({ ...pg, items: pg.items.map(apply) })) } : d,
    );
    qc.setQueriesData<InfiniteData<FeedPage>>({ queryKey: ["community", "profile-posts"] }, (d) =>
      d ? { ...d, pages: d.pages.map((pg) => ({ ...pg, items: pg.items.map(apply) })) } : d,
    );
    qc.setQueryData<Post>(["community", "post", id], (p) => (p ? apply(p) : p));
  };
}

export function useToggleLike() {
  const patch = usePatchPost();
  return useMutation({
    mutationFn: (p: Post) =>
      api<{ liked: boolean; like_count: number }>(`/community/posts/${p.id}/like`, { method: p.liked_by_me ? "DELETE" : "POST" }),
    onMutate: (p) => patch(p.id, { liked_by_me: !p.liked_by_me, like_count: Math.max(0, p.like_count + (p.liked_by_me ? -1 : 1)) }),
    onSuccess: (r, p) => patch(p.id, { liked_by_me: r.liked, like_count: r.like_count }),
    onError: (_e, p) => patch(p.id, { liked_by_me: p.liked_by_me, like_count: p.like_count }),
  });
}

export function useRegisterView() {
  const patch = usePatchPost();
  return useMutation({
    mutationFn: (v: { id: string; watched: number }) =>
      api<{ counted: boolean; view_count: number }>(`/community/posts/${v.id}/view`, { method: "POST", body: { watched_seconds: v.watched } }),
    onSuccess: (r, v) => patch(v.id, { view_count: r.view_count }),
  });
}

export function useShare() {
  const patch = usePatchPost();
  return useMutation({
    mutationFn: (v: { id: string; channel: string }) =>
      api<{ counted: boolean; share_count: number; url: string }>(`/community/posts/${v.id}/share`, { method: "POST", body: { channel: v.channel } }),
    onSuccess: (r, v) => patch(v.id, { share_count: r.share_count }),
  });
}

function useInvalidateCommunity() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["community"] });
    qc.invalidateQueries({ queryKey: ["projects"] });
  };
}

export function usePublish() {
  const inv = useInvalidateCommunity();
  return useMutation({ mutationFn: (body: PublishIn) => api<Post>("/community/posts", { method: "POST", body }), onSuccess: inv });
}

export function useUpdatePost() {
  const inv = useInvalidateCommunity();
  return useMutation({
    mutationFn: ({ id, ...body }: { id: string; title?: string; description?: string; category?: string | null; visibility?: string }) =>
      api<Post>(`/community/posts/${id}`, { method: "PATCH", body }),
    onSuccess: inv,
  });
}

export function useDeletePost() {
  const inv = useInvalidateCommunity();
  return useMutation({ mutationFn: (id: string) => api<void>(`/community/posts/${id}`, { method: "DELETE" }), onSuccess: inv });
}

export function useComments(postId: string, limit = 20) {
  return useQuery({
    queryKey: ["community", "comments", postId, limit],
    queryFn: () => api<Page<Comment>>(`/community/posts/${postId}/comments`, { query: { limit } }),
  });
}

export function useReplies(commentId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["community", "replies", commentId],
    queryFn: () => api<Page<Comment>>(`/community/comments/${commentId}/replies`, { query: { limit: 50 } }),
    enabled,
  });
}

export function useAddComment(postId: string) {
  const qc = useQueryClient();
  const patch = usePatchPost();
  return useMutation({
    mutationFn: (body: { body: string; parent_id?: string | null }) =>
      api<Comment>(`/community/posts/${postId}/comments`, { method: "POST", body }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["community", "comments", postId] });
      qc.invalidateQueries({ queryKey: ["community", "replies"] });
      const post = qc.getQueryData<Post>(["community", "post", postId]);
      if (post) patch(postId, { comment_count: post.comment_count + 1 });
    },
  });
}

export function useCommentAction(postId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ c, action }: { c: Comment; action: "like" | "unlike" | "delete" }) =>
      action === "delete"
        ? api<void>(`/community/comments/${c.id}`, { method: "DELETE" })
        : api<void>(`/community/comments/${c.id}/like`, { method: action === "like" ? "POST" : "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["community", "comments", postId] });
      qc.invalidateQueries({ queryKey: ["community", "replies"] });
      qc.invalidateQueries({ queryKey: ["community", "post", postId] });
    },
  });
}

export function useReport() {
  return useMutation({
    mutationFn: (body: { target_type: "post" | "comment"; target_id: string; reason: ReportReason; details?: string }) =>
      api<void>("/community/reports", { method: "POST", body }),
  });
}

export function useFollow(username: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (on: boolean) =>
      api<{ following: boolean; followers: number }>(`/community/profiles/${username}/follow`, { method: on ? "POST" : "DELETE" }),
    onSuccess: (r) => {
      qc.setQueryData<PublicProfile>(["community", "profile", username], (p) => (p ? { ...p, is_following: r.following, followers: r.followers } : p));
      qc.invalidateQueries({ queryKey: ["community", "feed", "following"] });
    },
  });
}
