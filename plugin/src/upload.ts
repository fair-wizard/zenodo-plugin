// Runs an upload step by step. It lives outside the components, so closing the
// dialog does not stop it; after a page reload it is resumed by the user.
import { api, errorMessage, Submission } from './api'

type Listener = (submission: Submission) => void

const running = new Map<string, Listener>()

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

export function runUpload(submission: Submission, listener: Listener): void {
    const already = running.has(submission.id)
    running.set(submission.id, listener)
    if (already) return

    const loop = async () => {
        let current = submission
        let pause = 2000
        try {
            do {
                current = await api.advance(current.id)
                // Back off while the service is busy.
                if (current.busy) await wait(pause)
                pause = current.busy ? Math.min(pause * 2, 15000) : 2000
                running.get(current.id)?.(current)
            } while (current.state === 'pending' && !current.error)
        } catch (error) {
            running.get(current.id)?.({ ...current, error: errorMessage(error) })
        } finally {
            running.delete(submission.id)
        }
    }
    void loop()
}
