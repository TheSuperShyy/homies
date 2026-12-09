import { HeadSkeleton, TableSkeleton } from '@/components/skeleton';

/* Sized off `app/(app)/tenants/page.tsx`: the head and the search box, then one list of tenants. */
export default function Loading() {
  return (
    <>
      <HeadSkeleton />
      <TableSkeleton cols={5} rows={6} />
    </>
  );
}
