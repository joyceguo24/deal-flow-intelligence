import { render, screen, within } from '@testing-library/react'

import { IDS, source } from '@/test/fixtures'
import { apiError, mockApi, pending } from '@/test/mockApi'
import { renderWithViewer } from '@/test/renderWithViewer'

import { useOpenSource, type SourceTarget } from './sourceViewerContext'

function Opener({ target }: { readonly target: SourceTarget }) {
  const open = useOpenSource()
  return (
    <button type="button" onClick={() => open(target)}>
      Open
    </button>
  )
}

async function openViewer(target: SourceTarget) {
  const view = renderWithViewer(<Opener target={target} />)
  await view.user.click(screen.getByRole('button', { name: 'Open' }))
  return { ...view, dialog: await screen.findByRole('dialog', { name: 'Source' }) }
}

describe('SourceViewer', () => {
  it('highlights the cited range, scrolls it into view and names its page', async () => {
    const scroll = vi.spyOn(Element.prototype, 'scrollIntoView')
    mockApi({ [`GET /sources/${IDS.source}`]: source() })
    const { dialog } = await openViewer({ sourceId: IDS.source, charStart: 48, charEnd: 66 })
    const mark = await within(dialog).findByLabelText('Cited passage')
    expect(mark.tagName).toBe('MARK')
    expect(mark).toHaveTextContent('Seed round of $3M.')
    expect(within(dialog).getByTestId('source-text')).toHaveTextContent('Slide one. ARR of $2.1M and growing. Slide two. Seed round of $3M.')
    expect(within(dialog).getByText('Page 2')).toBeInTheDocument()
    expect(within(dialog).getByText('Founder material')).toBeInTheDocument()
    expect(scroll).toHaveBeenCalledWith({ block: 'center' })
  })

  it('shows the URL of a web source and no highlight without a range', async () => {
    mockApi({ [`GET /sources/${IDS.source2}`]: source({ id: IDS.source2, kind: 'web', title: 'Trade press', url: 'https://news.example/acme', founder_material: false, publisher: 'News Example', page_starts: [] }) })
    const { dialog } = await openViewer({ sourceId: IDS.source2 })
    expect(await within(dialog).findByRole('link', { name: 'https://news.example/acme' })).toHaveAttribute('rel', 'noopener noreferrer')
    expect(within(dialog).getByText('News Example')).toBeInTheDocument()
    expect(within(dialog).queryByText('Founder material')).toBeNull()
    expect(within(dialog).queryByLabelText('Cited passage')).toBeNull()
    expect(within(dialog).queryByText(/^Page/)).toBeNull()
  })

  it('never links to a URL that is not http or https', async () => {
    mockApi({ [`GET /sources/${IDS.source}`]: source({ url: 'javascript:alert(1)', founder_material: false }) })
    const { dialog } = await openViewer({ sourceId: IDS.source })
    expect(await within(dialog).findByText('Uploaded document')).toBeInTheDocument()
    expect(within(dialog).queryByRole('link')).toBeNull()
  })

  it('shows loading and error states, and closes', async () => {
    mockApi({ [`GET /sources/${IDS.source}`]: pending() })
    const first = await openViewer({ sourceId: IDS.source })
    expect(within(first.dialog).getByText('Loading the source…')).toBeInTheDocument()
    await first.user.click(within(first.dialog).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    first.unmount()

    mockApi({ [`GET /sources/${IDS.source}`]: apiError(404, 'Source not found.') })
    const second = await openViewer({ sourceId: IDS.source })
    expect(await within(second.dialog).findByText('Source not found.')).toBeInTheDocument()
  })

  it('refuses to open outside the provider', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    function Bare() {
      useOpenSource()
      return null
    }
    expect(() => render(<Bare />)).toThrow('useOpenSource must be used inside SourceViewerProvider.')
  })
})
