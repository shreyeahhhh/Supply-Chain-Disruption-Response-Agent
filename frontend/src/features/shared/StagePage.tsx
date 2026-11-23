import { Construction } from "lucide-react";
import type { NavItem } from "@/app/navigation";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState, Panel } from "@/components/ui";

/**
 * Honest placeholder for pages delivered in a later frontend stage. It shows no data at all (no mock metrics),
 * only what the page will do and which stage delivers it.
 */
export function StagePage({ item }: { item: NavItem }) {
  return (
    <>
      <PageHeader eyebrow={item.section} title={item.label} description={item.description} />
      <Panel>
        <EmptyState icon={<Construction size={20} />} title={`Delivered in Stage ${item.stage}`}>
          This workspace is part of the approved frontend plan and will be connected to the backend in Stage {item.stage}.
          No figures are shown until they come from the backend.
        </EmptyState>
      </Panel>
    </>
  );
}
