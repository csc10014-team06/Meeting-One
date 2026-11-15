import * as Dialog from "@radix-ui/react-dialog";
import type { ReactNode } from "react";
import { Icon } from "./Icon";
import { t } from "@/strings.vi";

/** Radix dialog with the prototype's .overlay / .modal look (focus trap, Esc, aria come from Radix). */
export function Modal({ open, onOpenChange, title, description, children, footer, wide }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: ReactNode; description?: ReactNode;
  children?: ReactNode; footer?: ReactNode; wide?: boolean;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay">
          <Dialog.Content className="modal" style={wide ? { maxWidth: 680 } : undefined}>
            <div className="modal-head">
              <div>
                <Dialog.Title asChild><h3>{title}</h3></Dialog.Title>
                <Dialog.Description asChild><p>{description ?? ""}</p></Dialog.Description>
              </div>
              <Dialog.Close className="close" aria-label={t.common.close}><Icon name="x" /></Dialog.Close>
            </div>
            {children}
            {footer && <div className="modal-foot">{footer}</div>}
          </Dialog.Content>
        </Dialog.Overlay>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
