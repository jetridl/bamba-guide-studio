import { useState } from "react"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { Link, useNavigate } from "react-router"
import { ChevronLeft } from "lucide-react"
import { z } from "zod"

import { Banner } from "@/components/bamba/Banner"
import { ActionButton } from "@/components/bamba/Button"
import { Field, inputClass, textareaClass } from "@/components/bamba/Field"
import { api } from "@/lib/api"
import { cn } from "@/lib/utils"

const newGuideSchema = z.object({
  title: z.string().trim().min(1, "Give the poem's title."),
  author: z.string().trim().min(1, "Give the poet's name."),
  year: z
    .string()
    .trim()
    .refine((value) => value === "" || /^-?\d{1,4}$/.test(value), "A year, such as 1794, or leave it empty."),
  text: z.string().trim().min(1, "Paste the poem."),
})

type NewGuideForm = z.infer<typeof newGuideSchema>

/**
 * Start a guide from a poem. The Studio splits the text into stanzas and lines,
 * makes one chunk per stanza, and opens a first session with the whole poem.
 */
export function NewGuidePage() {
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const form = useForm<NewGuideForm>({
    resolver: zodResolver(newGuideSchema),
    defaultValues: { title: "", author: "", year: "", text: "" },
  })
  const errors = form.formState.errors

  async function onSubmit(values: NewGuideForm) {
    setError(null)
    try {
      const guide = await api.createGuide({
        title: values.title,
        author: values.author,
        year: values.year ? Number(values.year) : null,
        text: values.text,
      })
      navigate(`/guides/${guide.id}`)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not start the guide.")
    }
  }

  return (
    <main className="min-h-dvh bg-linear-to-b from-bamba-bg-top to-bamba-bg text-bamba-ink">
      <div className="mx-auto w-full max-w-3xl px-5 pt-3 pb-10 md:px-8 md:pt-5">
        <Link to="/guides" className="inline-flex h-11 items-center gap-1.5 text-base text-bamba-quiet no-underline">
          <ChevronLeft className="size-5" />
          Guides
        </Link>
        <h1 className="mt-2 font-heading text-[34px] leading-tight font-bold md:text-5xl">A new guide</h1>
        <p className="mt-2 text-[15px] leading-relaxed text-bamba-muted">
          Start from the poem. Leave a blank line between stanzas: the Studio makes one chunk per stanza and a first
          session with the whole poem, and you shape the rest in the editor.
        </p>

        <form className="mt-6 flex flex-col gap-5" onSubmit={form.handleSubmit(onSubmit)}>
          <div className="grid gap-5 md:grid-cols-2">
            <Field label="Poem title">
              <input className={inputClass} {...form.register("title")} />
            </Field>
            <Field label="Poet">
              <input className={inputClass} {...form.register("author")} />
            </Field>
          </div>
          <Field label="Year" hint="Optional." className="md:max-w-48">
            <input className={inputClass} inputMode="numeric" {...form.register("year")} />
          </Field>
          <Field label="The poem" hint="Exactly as it should read. Blank lines separate stanzas.">
            <textarea className={cn(textareaClass, "min-h-[360px] font-heading text-lg")} {...form.register("text")} />
          </Field>

          {errors.title || errors.author || errors.year || errors.text ? (
            <p className="text-sm text-bamba-block-ink">
              {errors.title?.message ?? errors.author?.message ?? errors.year?.message ?? errors.text?.message}
            </p>
          ) : null}
          {error ? (
            <Banner tone="warn" role="alert">
              {error}
            </Banner>
          ) : null}

          <ActionButton variant="primary" size="pinned" disabled={form.formState.isSubmitting} type="submit">
            Start the guide
          </ActionButton>
        </form>
      </div>
    </main>
  )
}
