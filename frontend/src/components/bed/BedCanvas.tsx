import type { MouseEvent, RefObject } from 'react'
import type { Placement } from '../../api/garden'
import type { Shape, ResizeCorner } from '../../lib/geometry'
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
  editXNum: number
  editYNum: number
  editWNum: number
  editHNum: number
  editShape: Shape
  editDimsValid: boolean
  showHandles: boolean
  handleRefs: Record<ResizeCorner, RefObject<SVGRectElement | null>>
  registerNode: (id: number, el: SVGGElement | null) => void
  /** Pointer click on a placement (the parent ignores clicks right after a drag). */
  onPlacementClick: (id: number) => void
  /** Enter key on a placement. */
  onPlacementSelect: (id: number) => void
}

const PALETTE = [
  '#4CAF50', '#2196F3', '#FF9800', '#9C27B0',
  '#F44336', '#009688', '#795548', '#607D8B',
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
  editXNum,
  editYNum,
  editWNum,
  editHNum,
  editShape,
  editDimsValid,
  showHandles,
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
        fill="var(--gray-50)"
        stroke="var(--gray-600)"
        strokeWidth={2}
      />
      {placements.map(p => {
        const isSelected = p.id === selectedId
        // While selected, render from the live edit state (so drag/resize and
        // the number inputs track in real time); otherwise from server state.
        const useEditValues = isSelected && editDimsValid
        const live = liveDrag && liveDrag.id === p.id ? liveDrag : null
        const invalidDrop = !!live && !live.valid
        const xInches = live ? live.x : useEditValues ? editXNum : p.x_inches
        const yInches = live ? live.y : useEditValues ? editYNum : p.y_inches
        const widthInches = useEditValues ? editWNum : p.width_inches
        const heightInches = useEditValues ? editHNum : p.height_inches
        const shapeToRender = useEditValues ? editShape : p.shape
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
                stroke={invalidDrop ? '#d32f2f' : isSelected ? 'var(--gray-800)' : 'none'}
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
                stroke={invalidDrop ? '#d32f2f' : isSelected ? 'var(--gray-800)' : 'none'}
                strokeWidth={2}
              />
            )}
            <text
              x={cx}
              y={cy}
              textAnchor="middle"
              dominantBaseline="middle"
              fontSize={10}
              fill="#fff"
              pointerEvents="none"
            >
              {p.plant_name}
            </text>
          </g>
        )
      })}
      {showHandles &&
        (['tl', 'tr', 'bl', 'br'] as ResizeCorner[]).map(corner => {
          const { x: hx, y: hy } = handleAnchor(
            corner, { x: editXNum, y: editYNum, width: editWNum, height: editHNum }, pxPerInch,
          )
          return (
            <rect
              key={corner}
              ref={handleRefs[corner]}
              x={hx - HANDLE_SIZE / 2}
              y={hy - HANDLE_SIZE / 2}
              width={HANDLE_SIZE}
              height={HANDLE_SIZE}
              fill="#fff"
              stroke="var(--gray-800)"
              strokeWidth={1.5}
              style={{ cursor: HANDLE_CURSORS[corner], touchAction: 'none' }}
              onClick={e => e.stopPropagation()}
            />
          )
        })}
    </svg>
  )
}
