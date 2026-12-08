import type { MouseEvent, RefObject } from 'react'
import type { Bed } from '../../api/garden'
import type { Container } from '../../api/containers'
import type { ResizeCorner } from '../../lib/geometry'
import type { ParsedEdit } from '../../lib/editBox'
import { HANDLE_CURSORS, HANDLE_SIZE, handleAnchor } from '../../lib/resize'

interface Props {
  svgRef: RefObject<SVGSVGElement | null>
  svgWidth: number
  svgHeight: number
  pxPerInch: number
  creating: boolean
  busy: boolean
  onCanvasClick: (e: MouseEvent<SVGRectElement>) => void
  beds: Bed[]
  containers: Container[]
  selected: { type: 'bed' | 'container'; id: number } | null
  /** The selected shape's parsed edit box; null when nothing is selected or the box is invalid. */
  editBox: ParsedEdit | null
  /** Registers the selected shape's <g> under its `${type}:${id}` key (for drag-to-move). */
  registerNode: (key: string, el: SVGGElement | null) => void
  handleRefs: Record<ResizeCorner, RefObject<SVGRectElement | null>>
  onSelectShape: (type: 'bed' | 'container', id: number) => void
}

// Fills and label color are tokens (see tokens.css) chosen for the dark canvas.
const BED_COLOR = 'var(--map-bed)'
const CONTAINER_COLOR = 'var(--map-container)'
const LABEL_COLOR = 'var(--map-label)'

/** The whole-garden SVG: background, beds, containers and the selected shape's resize handles. */
export default function MapCanvas({
  svgRef,
  svgWidth,
  svgHeight,
  pxPerInch,
  creating,
  busy,
  onCanvasClick,
  beds,
  containers,
  selected,
  editBox,
  registerNode,
  handleRefs,
  onSelectShape,
}: Props) {
  return (
    <svg
      ref={svgRef}
      width={svgWidth}
      height={svgHeight}
      viewBox={`0 0 ${svgWidth} ${svgHeight}`}
      className="bed-canvas"
      role="img"
      aria-label="Whole garden map"
    >
      <rect
        x={0}
        y={0}
        width={svgWidth}
        height={svgHeight}
        fill="var(--canvas-bg)"
        stroke="var(--canvas-border)"
        strokeWidth={2}
        onClick={onCanvasClick}
        style={{ cursor: creating || busy ? 'default' : 'crosshair' }}
      />
      {beds.map(bed => {
        const isSelected = selected?.type === 'bed' && selected.id === bed.id
        // While selected, render from the live edit state (so drag/resize and
        // the number inputs track in real time); otherwise from server state.
        const useEditValues = isSelected && editBox !== null
        const xInches = useEditValues ? editBox.x : bed.x_inches
        const yInches = useEditValues ? editBox.y : bed.y_inches
        const widthInches = useEditValues ? editBox.width : bed.width_inches
        const heightInches = useEditValues ? editBox.height : bed.height_inches
        const x = xInches * pxPerInch
        const y = yInches * pxPerInch
        const w = widthInches * pxPerInch
        const h = heightInches * pxPerInch
        return (
          <g
            key={`bed-${bed.id}`}
            ref={isSelected ? el => registerNode(`bed:${bed.id}`, el) : undefined}
            onClick={e => {
              e.stopPropagation()
              onSelectShape('bed', bed.id)
            }}
            role="button"
            tabIndex={0}
            onKeyDown={e => {
              if (e.key === 'Enter') {
                e.stopPropagation()
                onSelectShape('bed', bed.id)
              }
            }}
            aria-label={`Bed ${bed.name}`}
            style={{
              cursor: isSelected ? 'move' : 'pointer',
              touchAction: isSelected ? 'none' : undefined,
            }}
          >
            <rect
              x={x}
              y={y}
              width={w}
              height={h}
              fill={BED_COLOR}
              fillOpacity={isSelected ? 1 : 0.85}
              stroke={isSelected ? 'var(--canvas-select)' : 'none'}
              strokeWidth={2}
            />
            <text
              x={x + w / 2}
              y={y + h / 2}
              textAnchor="middle"
              dominantBaseline="middle"
              fontSize={10}
              fill={LABEL_COLOR}
              pointerEvents="none"
            >
              {bed.name}
            </text>
          </g>
        )
      })}
      {containers.map(c => {
        const isSelected = selected?.type === 'container' && selected.id === c.id
        const useEditValues = isSelected && editBox !== null
        const xInches = useEditValues ? editBox.x : c.x_inches
        const yInches = useEditValues ? editBox.y : c.y_inches
        const widthInches = useEditValues ? editBox.width : c.width_inches
        const heightInches = useEditValues ? editBox.height : c.height_inches
        const shapeToRender = useEditValues ? editBox.shape : c.shape
        const x = xInches * pxPerInch
        const y = yInches * pxPerInch
        const w = widthInches * pxPerInch
        const h = heightInches * pxPerInch
        const cx = x + w / 2
        const cy = y + h / 2
        return (
          <g
            key={`container-${c.id}`}
            ref={isSelected ? el => registerNode(`container:${c.id}`, el) : undefined}
            onClick={e => {
              e.stopPropagation()
              onSelectShape('container', c.id)
            }}
            role="button"
            tabIndex={0}
            onKeyDown={e => {
              if (e.key === 'Enter') {
                e.stopPropagation()
                onSelectShape('container', c.id)
              }
            }}
            aria-label={`Container ${c.name}`}
            style={{
              cursor: isSelected ? 'move' : 'pointer',
              touchAction: isSelected ? 'none' : undefined,
            }}
          >
            {shapeToRender === 'circle' ? (
              <circle
                cx={cx}
                cy={cy}
                r={(w + h) / 4}
                fill={CONTAINER_COLOR}
                fillOpacity={isSelected ? 1 : 0.85}
                stroke={isSelected ? 'var(--canvas-select)' : 'none'}
                strokeWidth={2}
              />
            ) : (
              <rect
                x={x}
                y={y}
                width={w}
                height={h}
                fill={CONTAINER_COLOR}
                fillOpacity={isSelected ? 1 : 0.85}
                stroke={isSelected ? 'var(--canvas-select)' : 'none'}
                strokeWidth={2}
              />
            )}
            <text
              x={cx}
              y={c.plant_name ? cy - 6 : cy}
              textAnchor="middle"
              dominantBaseline="middle"
              fontSize={10}
              fill={LABEL_COLOR}
              pointerEvents="none"
            >
              {c.name}
            </text>
            {c.plant_name && (
              <text
                x={cx}
                y={cy + 8}
                textAnchor="middle"
                dominantBaseline="middle"
                fontSize={8}
                fill={LABEL_COLOR}
                pointerEvents="none"
              >
                {c.plant_name}
              </text>
            )}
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
