using System.Collections.Generic;
using System.Text;
using ColossalFramework;
using UnityEngine;

namespace SkylinesAgentBridge
{
    public static class Survey
    {
        private const int MaxSamples = 512;
        private const float MaxMapCoordinate = 8640f;
        private const float WaterMargin = 0.2f;
        private const float DefaultCoordinate = 99999f;

        public static CommandResult BuildSummaryJson()
        {
            CommandResult summary = GameState.BuildSummaryJson();
            if (!summary.Ok)
            {
                return summary;
            }

            StringBuilder json = new StringBuilder(summary.Json);
            json.Insert(json.Length - 1, BuildMetricsJson());
            return CommandResult.FromJson(json.ToString());
        }

        private static string BuildMetricsJson()
        {
            DistrictPopulationData population = DistrictManager.instance.m_districts.m_buffer[0].m_populationData;
            EconomyManager economy = EconomyManager.instance;

            StringBuilder json = new StringBuilder();
            json.Append(",\"mayor\":{\"population\":").Append(population.m_finalCount)
                .Append(",\"weeklyDelta\":").Append(population.GetWeeklyDelta())
                .Append(",\"cashRaw\":").Append(economy.LastCashAmount)
                .Append(",\"deltaRaw\":").Append(economy.LastCashDelta).Append("}");
            return json.ToString();
        }

        public static CommandResult Check(string body)
        {
            List<string> points = JsonUtil.GetObjectArray(body, "points");
            if (points.Count == 0 || points.Count > MaxSamples)
            {
                return CommandResult.Fail("Expected 1-512 points.");
            }

            TerrainManager terrain = TerrainManager.instance;
            Building[] buildings = BuildingManager.instance.m_buildings.m_buffer;
            List<Vector3> obstacles = CollectObstacles(buildings);
            StringBuilder json = new StringBuilder("{\"ok\":true,\"samples\":[");

            for (int i = 0; i < points.Count; i++)
            {
                Vector3 position = new Vector3(
                    JsonUtil.GetPointNumber(points[i], "p", "x", DefaultCoordinate),
                    0f,
                    JsonUtil.GetPointNumber(points[i], "p", "z", DefaultCoordinate));

                if (Mathf.Abs(position.x) >= MaxMapCoordinate || Mathf.Abs(position.z) >= MaxMapCoordinate)
                {
                    return CommandResult.Fail("Outside map.");
                }

                float height = terrain.SampleRawHeightSmooth(position);
                float waterHeight = terrain.SampleRawHeightSmoothWithWater(position, false, 0f);
                bool blocked = GameAreaManager.instance.PointOutOfArea(position, 12f) ||
                    waterHeight > height + WaterMargin ||
                    IntersectsBuilding(position, obstacles);

                if (i > 0)
                {
                    json.Append(",");
                }

                json.Append("{\"cm\":").Append(Mathf.RoundToInt(waterHeight * 100f))
                    .Append(",\"blocked\":").Append(JsonUtil.Bool(blocked)).Append("}");
            }

            return CommandResult.FromJson(json.Append("]}").ToString());
        }

        private static List<Vector3> CollectObstacles(Building[] buildings)
        {
            List<Vector3> obstacles = new List<Vector3>();
            for (int i = 1; i < buildings.Length; i++)
            {
                if ((buildings[i].m_flags & Building.Flags.Created) == 0)
                {
                    continue;
                }

                Vector3 position = buildings[i].m_position;
                float width = buildings[i].Width;
                float length = buildings[i].Length;
                float radius = 13f + 4f * Mathf.Sqrt(width * width + length * length);
                position.y = radius * radius;
                obstacles.Add(position);
            }

            return obstacles;
        }

        private static bool IntersectsBuilding(Vector3 position, List<Vector3> obstacles)
        {
            for (int i = 0; i < obstacles.Count; i++)
            {
                Vector3 delta = obstacles[i] - position;
                if (delta.x * delta.x + delta.z * delta.z < obstacles[i].y)
                {
                    return true;
                }
            }

            return false;
        }
    }
}
