import type { MouseEvent, RefObject } from 'react'
import type { Placement } from '../../api/garden'
import type { ResizeCorner } from '../../lib/geometry'
import type { ParsedEdit } from '../../lib/editBox'
import { HANDLE_CURSORS, HANDLE_SIZE, handleAnchor } from '../../lib/resize'

interface Props {
  svgRef: RefObject<SVGSVGElement | null>
  svgWidth: number
  svgHeight: number
  pxPerInch: number
  ariaLabel: string
  onCanvasClick: (e: MouseEvent<SVGSVGElement>) => void
  placements: Placement[]
  selectedId: number | null
  liveDrag: { id: number; x: number; y: number; valid: boolean } | null
  busy: boolean
  /** The selected placement's parsed edit box; null when nothing is selected or the box is invalid. */
  editBox: ParsedEdit | null
  handleRefs: Record<ResizeCorner, RefObject<SVGRectElement | null>>
  registerNode: (id: number, el: SVGGElement | null) => void
  /** Pointer click on a placement (the parent ignores clicks right after a drag). */
  onPlacementClick: (id: number) => void
  /** Enter key on a placement. */
  onPlacementSelect: (id: number) => void
}

// Fills and label color are tokens (see tokens.css) chosen for the dark canvas.
const PALETTE = [
  'var(--plant-1)', 'var(--plant-2)', 'var(--plant-3)', 'var(--plant-4)',
  'var(--plant-5)', 'var(--plant-6)', 'var(--plant-7)', 'var(--plant-8)',
]

function colorFor(id: number): string {
  return PALETTE[id % PALETTE.length]
}

/** The bed's SVG canvas: background, placements and the selected one's resize handles. */
export default function BedCanvas({
  svgRef,
  svgWidth,
  svgHeight,
  pxPerInch,
  ariaLabel,
  onCanvasClick,
  placements,
  selectedId,
  liveDrag,
  busy,
  editBox,
  handleRefs,
  registerNode,
  onPlacementClick,
  onPlacementSelect,
}: Props) {
  return (
    <svg
      ref={svgRef}
      width={svgWidth}
      height={svgHeight}
      viewBox={`0 0 ${svgWidth} ${svgHeight}`}
      className="bed-canvas"
      onClick={onCanvasClick}
      role="img"
      aria-label={ariaLabel}
    >
      <rect
        x={0}
        y={0}
        width={svgWidth}
        height={svgHeight}
        fill="var(--canvas-bg)"
        stroke="var(--canvas-border)"
        strokeWidth={2}
      />
      {placements.map(p => {
        const isSelected = p.id === selectedId
        // While selected, render from the live edit state (so drag/resize and
        // the number inputs track in real time); otherwise from server state.
        const useEditValues = isSelected && editBox !== null
        const live = liveDrag && liveDrag.id === p.id ? liveDrag : null
        const invalidDrop = !!live && !live.valid
        const xInches = live ? live.x : useEditValues ? editBox.x : p.x_inches
        const yInches = live ? live.y : useEditValues ? editBox.y : p.y_inches
        const widthInches = useEditValues ? editBox.width : p.width_inches
        const heightInches = useEditValues ? editBox.height : p.height_inches
        const shapeToRender = useEditValues ? editBox.shape : p.shape
        const x = xInches * pxPerInch
        const y = yInches * pxPerInch
        const w = widthInches * pxPerInch
        const h = heightInches * pxPerInch
        const cx = x + w / 2
        const cy = y + h / 2
        const color = colorFor(p.id)
        return (
          <g
            key={p.id}
            ref={el => registerNode(p.id, el)}
            onClick={e => {
              e.stopPropagation()
              onPlacementClick(p.id)
            }}
            role="button"
            tabIndex={0}
            onKeyDown={e => {
              if (e.key === 'Enter') {
                e.stopPropagation()
                onPlacementSelect(p.id)
              }
            }}
            aria-label={`${p.plant_name}, planted ${p.planted_date}`}
            style={{ cursor: busy ? 'default' : live ? 'grabbing' : 'grab', touchAction: 'none' }}
          >
            {(w < 24 || h < 24) && (
              // Invisible larger hit area so tiny plants are easy to grab
              <rect
                x={cx - Math.max(w, 24) / 2}
                y={cy - Math.max(h, 24) / 2}
                width={Math.max(w, 24)}
                height={Math.max(h, 24)}
                fill="transparent"
              />
            )}
            {shapeToRender === 'circle' ? (
              <circle
                cx={cx}
                cy={cy}
                r={(w + h) / 4}
                fill={color}
                fillOpacity={invalidDrop ? 0.5 : isSelected ? 1 : 0.75}
                stroke={invalidDrop ? 'var(--drop-bad)' : isSelected ? 'var(--canvas-select)' : 'none'}
                strokeWidth={2}
              />
            ) : (
              <rect
                x={x}
                y={y}
                width={w}
                height={h}
                fill={color}
                fillOpacity={invalidDrop ? 0.5 : isSelected ? 1 : 0.75}
                stroke={invalidDrop ? 'var(--drop-bad)' : isSelected ? 'var(--canvas-select)' : 'none'}
                strokeWidth={2}
              />
            )}
            <text
              x={cx}
              y={cy}
              textAnchor="middle"
              dominantBaseline="middle"
              fontSize={10}
              fill="var(--plant-label)"
              pointerEvents="none"
            >
              {p.plant_name}
            </text>
          </g>
        )
      })}
      {editBox !== null &&
        (['tl', 'tr', 'bl', 'br'] as ResizeCorner[]).map(corner => {
          const { x: hx, y: hy } = handleAnchor(
            corner, { x: editBox.x, y: editBox.y, width: editBox.width, height: editBox.height }, pxPerInch,
          )
          return (
            <rect
              key={corner}
              ref={handleRefs[corner]}
              x={hx - HANDLE_SIZE / 2}
              y={hy - HANDLE_SIZE / 2}
              width={HANDLE_SIZE}
              height={HANDLE_SIZE}
              fill="var(--handle-fill)"
              stroke="var(--handle-stroke)"
              strokeWidth={1.5}
              style={{ cursor: HANDLE_CURSORS[corner], touchAction: 'none' }}
              onClick={e => e.stopPropagation()}
            />
          )
        })}
    </svg>
  )
}
