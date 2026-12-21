// vatpilot-slicer: orients a part, places its supports and slices it with libslic3r (the core of PrusaSlicer).
//
// Does from the command line what only the PrusaSlicer GUI can do: mesh simplification, automatic orientation
// (the "Optimize orientation" button) and the export of the part with its supports.
//
// Two passes, to place the drain holes of a hollowed part in between:
//   1. vatpilot-slicer --profile <a.ini>... [--orient ...] [--hollow] --project <project.3mf> <part.stl>
//      (a .stl part is first simplified to within 10 µm, unless --no-simplify)
//      orients the part and writes a PrusaSlicer project; the drain holes are added to it.
//   2. vatpilot-slicer --profile <a.ini>... [--hollow] --sl1 <out.sl1> --stl <prefix> [--report <r.json>] <project.3mf>
//      keeps the orientation and the holes of the project, hollows, places the supports and slices.
// A solid part takes one pass: vatpilot-slicer --profile ... --sl1 ... --stl ... <part.stl>
// Writes <out.sl1>, <prefix>.stl (part, supports and pad), <prefix>-part.stl and <prefix>-supports.stl.
// A part read from a .3mf keeps its orientation: --orient only applies to a .stl.
// --orient quality|supports|height runs a method of the GUI; --orient up:x,y,z turns the direction x,y,z of the
// object frame towards the film (up), for a part whose visible faces must stay free of supports.
//
// Between the placement of the support points and the building of the supports, the points are corrected:
// - removed when they lie in the cavity of a hollowed part (PrusaSlicer hangs pillars there);
// - added under every island of the part left without a point;
// - removed from the --keep-clear x,y,z,radius zones (faces that must not bear a support mark), unless the point
//   holds an island: the report then lists it;
// - given a medium tip in the --medium-tips x,y,z,radius zones (mm, in the object frame centred on its bounding
//   box), light elsewhere.
// These corrections and the libslic3r patches are explained in docs/prusaslicer-fixes.md.
//
// --report writes what an agent needs to check the result: support point counts, abandoned points, warnings.
//
// PrusaSlicer is licensed under AGPL-3.0; this program, linked to libslic3r, is too.

#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "libslic3r/libslic3r.h"
#include "libslic3r/AABBMesh.hpp"
#include "libslic3r/ClipperUtils.hpp"
#include "libslic3r/Config.hpp"
#include "libslic3r/FileReader.hpp"
#include "libslic3r/Geometry.hpp"
#include "libslic3r/Format/3mf.hpp"
#include "libslic3r/Format/STL.hpp"
#include "libslic3r/MinAreaBoundingBox.hpp"
#include "libslic3r/Model.hpp"
#include "libslic3r/PrintConfig.hpp"
#include "libslic3r/QuadricEdgeCollapse.hpp"
#include "libslic3r/SLA/Rotfinder.hpp"
#include "libslic3r/SLAPrint.hpp"
#include "libslic3r/TriangleMesh.hpp"
#include "libslic3r/TriangleMeshSlicer.hpp"

using namespace Slic3r;
using json = nlohmann::ordered_json;

namespace {

using Orienter = Vec2d (*)(const ModelObject &, const sla::RotOptimizeParams &);

// The three methods of the GUI "Optimize orientation" button (RotoptimizeJob).
const std::map<std::string, Orienter> ORIENTERS = {
    {"quality", sla::find_best_misalignment_rotation},
    {"supports", sla::find_least_supports_rotation},
    {"height", sla::find_min_z_height_rotation},
};

// Default accuracy of the GUI.
constexpr float ORIENTATION_ACCURACY = 0.75f;

// Deviation allowed by the mesh simplification, in mm: below the pixel of an MSLA printer (18 µm on a Mars 4 Ultra).
constexpr double SIMPLIFICATION_TOLERANCE = 0.01;

// Tip of the UVtools "Universal 0.05 - Medium Supports" profile, for the chosen zones.
constexpr float MEDIUM_TIP_DIAMETER = 0.8f;

// A point farther than this from the outer surface lies on the wall of a cavity, in mm.
constexpr double CAVITY_DEPTH = 1.0;

// An island is held by a point closer than this, in plan and in height, in mm.
constexpr double ISLAND_REACH = 1.0;

// A connected tip touches its point: beyond this distance to the support mesh, the point is alone, in mm.
constexpr double TIP_REACH = 0.5;

struct Zone
{
    Vec3d centre;
    double radius;
};

struct Arguments
{
    std::string orientation = "supports";
    bool hollow = false;
    bool simplify = true;
    std::vector<std::string> profiles;
    std::string project;
    std::string sl1;
    std::string stl;
    std::string report;
    std::string part;
    std::vector<Zone> medium_zones;
    std::vector<Zone> clear_zones;
    Vec3d up = Vec3d::Zero(); // set by --orient up:x,y,z
};

[[noreturn]] void fail(const std::string &message)
{
    std::cerr << "vatpilot-slicer: " << message << std::endl;
    std::exit(1);
}

Zone read_zone(const std::string &text)
{
    std::vector<double> values;
    std::stringstream stream(text);
    std::string value;
    while (std::getline(stream, value, ','))
        values.push_back(std::stod(value));
    if (values.size() != 4 || values[3] <= 0)
        fail("zone expected as x,y,z,radius: " + text);
    return {Vec3d(values[0], values[1], values[2]), values[3]};
}

Vec3d read_direction(const std::string &text)
{
    std::vector<double> values;
    std::stringstream stream(text);
    std::string value;
    while (std::getline(stream, value, ','))
        values.push_back(std::stod(value));
    if (values.size() != 3)
        fail("direction expected as up:x,y,z: " + text);
    const Vec3d direction(values[0], values[1], values[2]);
    if (direction.norm() < 1e-6)
        fail("the up direction cannot be zero: " + text);
    return direction.normalized();
}

Arguments read_arguments(int argc, char **argv)
{
    Arguments arguments;
    for (int i = 1; i < argc; ++i) {
        const std::string option = argv[i];
        const bool has_value = i + 1 < argc;
        if (option == "--orient" && has_value) {
            arguments.orientation = argv[++i];
        } else if (option == "--no-simplify") {
            arguments.simplify = false;
        } else if (option == "--hollow") {
            arguments.hollow = true;
        } else if (option == "--project" && has_value) {
            arguments.project = argv[++i];
        } else if (option == "--profile" && has_value) {
            arguments.profiles.emplace_back(argv[++i]);
        } else if (option == "--medium-tips" && has_value) {
            arguments.medium_zones.push_back(read_zone(argv[++i]));
        } else if (option == "--keep-clear" && has_value) {
            arguments.clear_zones.push_back(read_zone(argv[++i]));
        } else if (option == "--sl1" && has_value) {
            arguments.sl1 = argv[++i];
        } else if (option == "--stl" && has_value) {
            arguments.stl = argv[++i];
        } else if (option == "--report" && has_value) {
            arguments.report = argv[++i];
        } else if (option.rfind("--", 0) == 0) {
            fail("unknown option or missing value: " + option);
        } else {
            arguments.part = option;
        }
    }
    const bool slices = !arguments.sl1.empty() && !arguments.stl.empty();
    const bool prepares = !arguments.project.empty();
    if (arguments.part.empty() || arguments.profiles.empty() || slices == prepares)
        fail("usage: vatpilot-slicer --profile <a.ini> [--profile <b.ini>...] [--orient "
             "quality|supports|height|none|up:x,y,z] [--hollow] [--no-simplify] [--medium-tips x,y,z,radius...] "
             "[--keep-clear x,y,z,radius...] "
             "(--project <project.3mf> | --sl1 <out.sl1> --stl <prefix> [--report <report.json>]) "
             "<part.stl|project.3mf>");
    if (arguments.orientation.rfind("up:", 0) == 0)
        arguments.up = read_direction(arguments.orientation.substr(3));
    else if (arguments.orientation != "none" && ORIENTERS.count(arguments.orientation) == 0)
        fail("unknown orientation: " + arguments.orientation);
    return arguments;
}

// Like the PrusaSlicer command line (CLI/LoadPrintData.cpp): profiles applied in order, over the defaults of
// the SLA mode.
DynamicPrintConfig load_profiles(const std::vector<std::string> &profiles, bool hollow)
{
    DynamicPrintConfig config;
    for (const std::string &profile : profiles) {
        DynamicPrintConfig loaded;
        loaded.load(profile, ForwardCompatibilitySubstitutionRule::Enable);
        config.apply(loaded);
    }
    const t_config_option_keys given = config.keys();
    config.option<ConfigOptionEnum<PrinterTechnology>>("printer_technology", true)->value = ptSLA;
    config.set_key_value("hollowing_enable", new ConfigOptionBool(hollow));

    SLAFullPrintConfig full;
    full.output_filename_format.value = "[input_filename_base].sl1";
    full.apply(config, true);
    config.apply(full, true);

    // The defaults enable the resin overrides (material_ow_*), which would overwrite the print profile (bottom
    // layers, support tips...): without a value in a profile, they stay disabled, as in the GUI.
    for (const std::string &key : config.keys()) {
        const bool override_key = key.rfind("material_ow_", 0) == 0;
        const bool is_given = std::find(given.begin(), given.end(), key) != given.end();
        if (override_key && !is_given)
            config.set_deserialize_strict(key, "nil");
    }

    const std::string invalid = config.validate();
    if (!invalid.empty())
        fail("invalid profiles: " + invalid);
    return config;
}

// Removes the triangles that bring nothing: the quadric error of libslic3r is about the square of the deviation
// from the original surface (GUI "Simplify" tool).
json simplify(ModelObject &object)
{
    json counts = json::array();
    for (ModelVolume *volume : object.volumes) {
        indexed_triangle_set mesh = volume->mesh().its;
        const size_t before = mesh.indices.size();
        float error = float(SIMPLIFICATION_TOLERANCE * SIMPLIFICATION_TOLERANCE);
        its_quadric_edge_collapse(mesh, 0, &error);
        std::cout << "Simplification: " << before << " -> " << mesh.indices.size() << " triangles" << std::endl;
        counts.push_back({{"triangles_before", before}, {"triangles_after", mesh.indices.size()}});
        volume->set_mesh(TriangleMesh{std::move(mesh)});
    }
    object.invalidate_bounding_box();
    return counts;
}

// The rotation (Euler angles, as ModelInstance takes them) found by a method of the GUI.
Vec3d found_rotation(const ModelObject &object, Orienter orienter, const DynamicPrintConfig &config)
{
    const sla::RotOptimizeParams params = sla::RotOptimizeParams{}.accuracy(ORIENTATION_ACCURACY).print_config(&config);
    const Vec2d rotation = orienter(object, params);
    return {rotation.x(), rotation.y(), 0.};
}

// The rotation that turns the direction up of the object frame towards +Z.
Vec3d rotation_towards_up(const Vec3d &up)
{
    const Eigen::Matrix3d matrix = Eigen::Quaterniond::FromTwoVectors(up, Vec3d::UnitZ()).toRotationMatrix();
    return Geometry::extract_rotation(matrix);
}

// Like RotoptimizeJob::finalize: the rotation, then a turn around Z for a minimal landscape footprint, then the part
// laid back on the bed.
void orient(ModelObject &object, const Vec3d &rotation)
{
    for (ModelInstance *instance : object.instances) {
        instance->set_rotation(rotation);
        const Polygon hull = object.convex_hull_2d(instance->get_transformation().get_matrix());
        if (hull.empty())
            continue;
        MinAreaBoundigBox box(hull, MinAreaBoundigBox::pcConvex);
        double turn = box.angle_to_X();
        if (box.width() < box.height())
            turn += PI / 2;
        Vec3d angles = instance->get_rotation();
        angles.z() += turn;
        instance->set_rotation(angles);
    }
    object.invalidate_bounding_box();
    object.ensure_on_bed();
}

Vec2d bed_centre(const DynamicPrintConfig &config)
{
    return {config.opt_float("display_width") / 2, config.opt_float("display_height") / 2};
}

// Like Plater::export_stl_obj of the GUI: meshes of the sliced object, brought back to the frame of the part, then
// placed like the instance.
struct Meshes
{
    TriangleMesh part;
    TriangleMesh supports;
};

Meshes sliced_meshes(const SLAPrintObject &sliced, const ModelObject &object)
{
    const Transform3d to_part = sliced.trafo().inverse();
    const Transform3d placement = object.instances.front()->get_transformation().get_matrix();
    const bool mirrored = placement.matrix().block(0, 0, 3, 3).determinant() < 0;

    Meshes meshes;
    meshes.part = TriangleMesh{*sliced.get_mesh_to_print()};
    meshes.supports = sliced.support_mesh();
    meshes.supports.merge(sliced.pad_mesh());
    for (TriangleMesh *mesh : {&meshes.part, &meshes.supports}) {
        mesh->transform(to_part);
        mesh->transform(placement, mirrored);
    }
    return meshes;
}

// The GUI shows these warnings in its window (drilling failed, approximated mesh...).
json collect_warnings(const SLAPrint &print)
{
    json warnings = json::array();
    for (int step = 0; step < slapsCount; ++step)
        for (const PrintStateBase::Warning &warning : print.step_state_with_warnings(SLAPrintStep(step)).warnings)
            warnings.push_back(warning.message);
    for (const SLAPrintObject *object : print.objects())
        for (int step = 0; step < slaposCount; ++step)
            for (const PrintStateBase::Warning &warning :
                 object->step_state_with_warnings(SLAPrintObjectStep(step)).warnings)
                warnings.push_back(warning.message);
    return warnings;
}

struct PointCounts
{
    size_t placed = 0;
    size_t removed_in_cavities = 0;
    size_t added_under_islands = 0;
    size_t medium_tips = 0;
    size_t removed_from_clear_zones = 0;
    json kept_in_clear_zones = json::array();
};

bool in_a_zone(const Vec3d &position, const std::vector<Zone> &zones)
{
    for (const Zone &zone : zones)
        if ((position - zone.centre).norm() <= zone.radius)
            return true;
    return false;
}

json to_json(const Vec3d &v)
{
    return json::array({std::round(v.x() * 1000) / 1000, std::round(v.y() * 1000) / 1000,
                        std::round(v.z() * 1000) / 1000});
}

// Points placed by PrusaSlicer, corrected (see the header), in the frame of the print.
sla::SupportPoints correct_points(const SLAPrintObject &sliced, const ModelObject &object,
                                  const DynamicPrintConfig &config, const std::vector<Zone> &medium_zones,
                                  const std::vector<Zone> &clear_zones, PointCounts &counts)
{
    const Transform3d &to_print = sliced.trafo();
    const Transform3d to_object = to_print.inverse();
    const Vec3d object_centre = object.raw_mesh_bounding_box().center();
    const auto in_object = [&](const sla::SupportPoint &point) {
        return Vec3d(to_object * point.pos.cast<double>() - object_centre);
    };
    TriangleMesh outside = object.raw_mesh();
    outside.transform(to_print);
    const AABBMesh outer_surface(outside);

    const sla::SupportPoints &placed = sliced.get_support_points();
    counts.placed = placed.size();
    sla::SupportPoints points;
    for (const sla::SupportPoint &point : placed) {
        if (outer_surface.squared_distance(point.pos.cast<double>()) > CAVITY_DEPTH * CAVITY_DEPTH) {
            ++counts.removed_in_cavities;
            continue;
        }
        if (!point.is_island() && in_a_zone(in_object(point), clear_zones)) {
            ++counts.removed_from_clear_zones;
            continue;
        }
        points.push_back(point);
    }

    // Islands: parts of a layer that do not touch the layer below.
    const indexed_triangle_set &printed = *sliced.get_mesh_to_print();
    const AABBMesh surface(printed);
    const BoundingBoxf3 box = TriangleMesh(printed).bounding_box();
    const double layer_height = config.opt_float("layer_height");
    const float light_radius = float(config.opt_float("support_head_front_diameter") / 2);
    std::vector<float> levels;
    for (double z = box.min.z() + layer_height / 2; z < box.max.z(); z += layer_height)
        levels.push_back(float(z));
    const std::vector<ExPolygons> layers = slice_mesh_ex(printed, levels, MeshSlicingParamsEx{});
    for (size_t layer = 0; layer < layers.size(); ++layer) {
        for (const ExPolygon &island : layers[layer]) {
            if (layer > 0 && !intersection_ex(ExPolygons{island}, layers[layer - 1]).empty())
                continue;
            const ExPolygons reach = offset_ex(island, scaled<float>(ISLAND_REACH));
            const bool held = std::any_of(points.begin(), points.end(), [&](const sla::SupportPoint &point) {
                if (std::abs(point.pos.z() - levels[layer]) > ISLAND_REACH)
                    return false;
                const Point plan = Point::new_scale(point.pos.x(), point.pos.y());
                return std::any_of(reach.begin(), reach.end(),
                                   [&](const ExPolygon &area) { return area.contains(plan); });
            });
            if (held)
                continue;
            const Point centre = island.contour.centroid();
            const Vec3d below(unscale<double>(centre.x()), unscale<double>(centre.y()), levels[layer] - layer_height / 2);
            int triangle = 0;
            Vec3d on_surface;
            surface.squared_distance(below, triangle, on_surface);
            points.push_back({on_surface.cast<float>(), light_radius, sla::SupportPointType::island});
            ++counts.added_under_islands;
        }
    }

    // A point left in a keep-clear zone holds an island: removing it would start the part in mid-air.
    for (const sla::SupportPoint &point : points)
        if (in_a_zone(in_object(point), clear_zones))
            counts.kept_in_clear_zones.push_back(to_json(in_object(point)));

    for (sla::SupportPoint &point : points) {
        if (!in_a_zone(in_object(point), medium_zones))
            continue;
        point.head_front_radius = MEDIUM_TIP_DIAMETER / 2;
        ++counts.medium_tips;
    }
    return points;
}

// PrusaSlicer silently drops a point it cannot connect to the bed nor to the part
// (DefaultSupportTree::routing_to_model): the part then starts in mid-air there.
json abandoned_points(const SLAPrintObject &sliced, const ModelObject &object)
{
    const AABBMesh supports(sliced.support_mesh());
    const Transform3d to_object = sliced.trafo().inverse();
    const Transform3d placement = object.instances.front()->get_transformation().get_matrix();
    const Vec3d object_centre = object.raw_mesh_bounding_box().center();
    json abandoned = json::array();
    for (const sla::SupportPoint &point : sliced.get_support_points()) {
        const Vec3d position = point.pos.cast<double>();
        if (supports.squared_distance(position) <= TIP_REACH * TIP_REACH)
            continue;
        const Vec3d in_object = to_object * position;
        abandoned.push_back({{"object_frame", to_json(in_object - object_centre)},
                             {"print_frame", to_json(placement * in_object)},
                             {"island", point.is_island()}});
    }
    return abandoned;
}

void write_stl(const std::string &path, TriangleMesh mesh)
{
    if (!store_stl(path.c_str(), &mesh, true))
        fail("cannot write " + path);
}

} // namespace

int main(int argc, char **argv)
{
    const Arguments arguments = read_arguments(argc, argv);
    DynamicPrintConfig config = load_profiles(arguments.profiles, arguments.hollow);
    json report;
    report["input"] = arguments.part;
    report["hollowed"] = arguments.hollow;

    Model model = FileReader::load_model(arguments.part);
    const bool from_project = FileReader::is_project_file(arguments.part);
    if (model.objects.size() != 1)
        fail("the file must hold a single part: " + arguments.part);
    ModelObject &object = *model.objects.front();

    if (!from_project && arguments.simplify)
        report["simplification"] = simplify(object);
    if (!from_project && arguments.orientation != "none") {
        std::cout << "Orientation (" << arguments.orientation << ")..." << std::endl;
        if (arguments.up.isZero())
            orient(object, found_rotation(object, ORIENTERS.at(arguments.orientation), config));
        else
            orient(object, rotation_towards_up(arguments.up));
    }
    model.center_instances_around_point(bed_centre(config));

    if (!arguments.project.empty()) {
        if (!store_3mf(arguments.project.c_str(), &model, &config, false))
            fail("cannot write " + arguments.project);
        std::cout << "Project written: " << arguments.project << std::endl;
        return 0;
    }
    std::cout << "Drain holes: " << object.sla_drain_holes.size() << std::endl;
    report["drain_holes"] = object.sla_drain_holes.size();

    SLAPrint print;
    print.set_status_callback([](const PrintBase::SlicingStatus &status) {
        if (status.percent >= 0)
            std::cout << status.percent << " % " << status.text << std::endl;
    });
    print.apply(model, config);
    const std::string invalid = print.validate();
    if (!invalid.empty())
        fail(invalid);

    PrintBase::TaskParams up_to_points;
    up_to_points.to_object_step = slaposSupportPoints;
    print.set_task(up_to_points);
    print.process();
    print.finalize();
    const SLAPrintObject *sliced = print.get_print_object_by_model_object_id(object.id());
    if (sliced == nullptr)
        fail("the part was not sliced");
    PointCounts counts;
    const sla::SupportPoints points = correct_points(*sliced, object, config, arguments.medium_zones,
                                                      arguments.clear_zones, counts);
    std::cout << "Support points: " << counts.placed << " placed by PrusaSlicer, " << counts.removed_in_cavities
              << " removed from cavities, " << counts.removed_from_clear_zones << " removed from keep-clear zones, "
              << counts.added_under_islands << " added under islands, " << counts.medium_tips << " with a medium tip"
              << std::endl;
    for (const json &point : counts.kept_in_clear_zones)
        std::cerr << "Warning: support point kept in a keep-clear zone, object frame " << point
                  << ": it holds an island" << std::endl;
    const Transform3f to_object = sliced->trafo().inverse().cast<float>();
    object.sla_support_points.clear();
    for (sla::SupportPoint point : points) {
        point.pos = to_object * point.pos;
        object.sla_support_points.push_back(point);
    }
    object.sla_points_status = sla::PointsStatus::UserModified;

    print.apply(model, config);
    print.set_task(PrintBase::TaskParams{});
    print.process();
    print.finalize();
    const json warnings = collect_warnings(print);
    for (const json &warning : warnings)
        std::cerr << "Warning: " << warning.get<std::string>() << std::endl;
    const json abandoned = abandoned_points(*sliced, object);
    for (const json &point : abandoned)
        std::cerr << "Warning: support point PrusaSlicer could not connect, object frame " << point["object_frame"]
                  << (point["island"].get<bool>() ? ": island that will start in mid-air" : "") << std::endl;
    print.export_print(arguments.sl1);

    const Meshes meshes = sliced_meshes(*sliced, object);
    TriangleMesh all = meshes.part;
    all.merge(meshes.supports);
    write_stl(arguments.stl + ".stl", all);
    write_stl(arguments.stl + "-part.stl", meshes.part);
    write_stl(arguments.stl + "-supports.stl", meshes.supports);

    const Vec3d rotation = object.instances.front()->get_rotation() * 180 / PI;
    std::cout << "Rotation applied (degrees): x " << rotation.x() << ", y " << rotation.y() << ", z " << rotation.z()
              << std::endl;

    if (!arguments.report.empty()) {
        const BoundingBoxf3 bounds = all.bounding_box();
        report["rotation_degrees"] = to_json(rotation);
        report["support_points"] = {{"placed_by_prusaslicer", counts.placed},
                                    {"removed_from_cavities", counts.removed_in_cavities},
                                    {"added_under_islands", counts.added_under_islands},
                                    {"medium_tips", counts.medium_tips},
                                    {"removed_from_keep_clear_zones", counts.removed_from_clear_zones},
                                    {"kept_in_keep_clear_zones", counts.kept_in_clear_zones},
                                    {"final", points.size()}};
        report["abandoned_points"] = abandoned;
        report["warnings"] = warnings;
        report["print_bounds"] = {{"min", to_json(bounds.min)}, {"max", to_json(bounds.max)}};
        std::ofstream file(arguments.report);
        file << report.dump(2) << std::endl;
        if (!file)
            fail("cannot write " + arguments.report);
    }
    return 0;
}
