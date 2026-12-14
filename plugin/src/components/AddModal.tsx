import { Button } from '@ds-wizard/plugin-sdk/ui/Button'
import { DialogBody, DialogFooter, DialogHeader } from '@ds-wizard/plugin-sdk/ui/Dialog'
import { ReactNode, useEffect, useRef } from 'react'

type Props = { title: string; onClose: () => void; onAdd: () => void; children: ReactNode }

// A modal of the plugin's own, for the settings: the wizard opens dialogs only
// for actions. It is the native dialog with the wizard's class, filled with the
// SDK's dialog parts. No form: the settings are already inside the wizard's.
export default function AddModal({ title, onClose, onAdd, children }: Props) {
    const dialog = useRef<HTMLDialogElement>(null)

    useEffect(() => dialog.current?.showModal(), [])

    return (
        <dialog ref={dialog} className="ui-dialog" aria-label={title} onClose={onClose}>
            <DialogHeader title={title} />
            {/* Room for a typehint's suggestions, which the body would clip. */}
            <DialogBody style={{ minBlockSize: 'min(26rem, 60vh)' }}>{children}</DialogBody>
            <DialogFooter>
                <Button variant="ghost" onClick={onClose}>
                    Cancel
                </Button>
                <Button variant="primary" onClick={onAdd}>
                    Add
                </Button>
            </DialogFooter>
        </dialog>
    )
}
