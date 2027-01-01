package io.github.pataclop.thermocline

import org.locationtech.jts.geom.Coordinate
import org.locationtech.jts.geom.Geometry
import org.locationtech.jts.geom.GeometryFactory
import org.locationtech.jts.geom.LineString
import org.locationtech.jts.geom.Location
import org.locationtech.jts.geom.Polygon
import org.locationtech.jts.algorithm.locate.IndexedPointInAreaLocator
import org.locationtech.jts.index.strtree.STRtree
import org.locationtech.jts.operation.linemerge.LineMerger
import org.locationtech.jts.operation.overlayng.OverlayNG
import org.locationtech.jts.operation.overlayng.OverlayNGRobust
import org.locationtech.jts.operation.polygonize.Polygonizer
import org.locationtech.jts.simplify.TopologyPreservingSimplifier
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.hypot

/**
 * Calculs des cartes, appeles par `thermocline/sheets/jts.py`.
 *
 * Les coordonnees voyagent en octets (x, y, x, y… en nombres de 8 octets): un
 * appel entre Python et Java par point prendrait des secondes.
 */
object Shapes {
    private val factory = GeometryFactory()
    private const val QUADRANT = 16 // arrondi des elargissements, comme Shapely

    private fun read(points: ByteArray): Array<Coordinate> {
        val values = ByteBuffer.wrap(points).order(ByteOrder.nativeOrder()).asDoubleBuffer()
        return Array(values.remaining() / 2) { Coordinate(values.get(2 * it), values.get(2 * it + 1)) }
    }

    @JvmStatic
    fun coordinates(shape: Geometry): ByteArray {
        val points = shape.coordinates
        val bytes = ByteBuffer.allocate(points.size * 16).order(ByteOrder.nativeOrder())
        points.forEach { bytes.putDouble(it.x).putDouble(it.y) }
        return bytes.array()
    }

    @JvmStatic fun line(points: ByteArray): Geometry = factory.createLineString(read(points))

    @JvmStatic fun polygon(points: ByteArray): Geometry = factory.createPolygon(read(points))

    @JvmStatic fun parts(shape: Geometry): Array<Geometry> = Array(shape.numGeometries, shape::getGeometryN)

    @JvmStatic fun exterior(shape: Geometry): Geometry = (shape as Polygon).exteriorRing

    @JvmStatic
    fun interiors(shape: Geometry): Array<Geometry> =
        (shape as Polygon).let { Array(it.numInteriorRing, it::getInteriorRingN) }

    @JvmStatic fun buffer(shape: Geometry, distance: Double): Geometry = shape.buffer(distance, QUADRANT)

    @JvmStatic
    fun simplify(shape: Geometry, tolerance: Double): Geometry =
        if (shape.isEmpty) shape else TopologyPreservingSimplifier.simplify(shape, tolerance)

    @JvmStatic
    fun intersection(a: Geometry, b: Geometry): Geometry = OverlayNGRobust.overlay(a, b, OverlayNG.INTERSECTION)

    @JvmStatic
    fun difference(a: Geometry, b: Geometry): Geometry = OverlayNGRobust.overlay(a, b, OverlayNG.DIFFERENCE)

    @JvmStatic
    fun union(shapes: Array<Geometry>): Geometry {
        val full = shapes.filterNot(Geometry::isEmpty)
        return if (full.isEmpty()) factory.createPolygon() else OverlayNGRobust.union(full)
    }

    @JvmStatic
    fun merge(lines: Array<Geometry>): Array<Geometry> {
        val merger = LineMerger().apply { add(lines.asList()) }
        return merger.mergedLineStrings.map { it as Geometry }.toTypedArray()
    }

    @JvmStatic
    fun polygonize(lines: Array<Geometry>): Array<Geometry> {
        val polygonizer = Polygonizer().apply { add(lines.asList()) }
        return polygonizer.polygons.map { it as Geometry }.toTypedArray()
    }

    /** Pour chaque face, les traits de cote qui l'ont a gauche moins ceux qui l'ont a droite. */
    @JvmStatic
    fun landVotes(faces: Array<Geometry>, lines: Array<Geometry>): IntArray {
        val votes = IntArray(faces.size)
        val inside = faces.map(::IndexedPointInAreaLocator)
        val tree = STRtree()
        faces.forEachIndexed { index, face -> tree.insert(face.envelopeInternal, index) }
        for (line in lines) {
            (line as LineString).coordinates.asList().zipWithNext { a, b ->
                val long = hypot(b.x - a.x, b.y - a.y)
                if (long >= 1e-6) for (side in intArrayOf(1, -1)) {
                    val spot = Coordinate(
                        (a.x + b.x) / 2 - side * (b.y - a.y) / long * 1e-4,
                        (a.y + b.y) / 2 + side * (b.x - a.x) / long * 1e-4,
                    )
                    for (index in tree.query(org.locationtech.jts.geom.Envelope(spot))) {
                        if (inside[index as Int].locate(spot) == Location.INTERIOR) votes[index] += side
                    }
                }
            }
        }
        return votes
    }
}
