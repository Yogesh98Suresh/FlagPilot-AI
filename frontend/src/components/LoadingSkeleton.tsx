export function LoadingSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-4">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="glass-3d rounded-2xl p-6 animate-pulse"
        >
          <div className="h-4 w-1/3 rounded bg-white/10 mb-3" />
          <div className="h-3 w-2/3 rounded bg-white/5 mb-2" />
          <div className="h-3 w-1/2 rounded bg-white/5" />
        </div>
      ))}
    </div>
  );
}
