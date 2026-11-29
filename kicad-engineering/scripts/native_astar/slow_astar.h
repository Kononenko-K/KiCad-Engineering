#pragma once
#include <stdint.h>

// Pre-expanded, row-major masks. Caller owns buffers. Index = (layer*h+y)*w+x.
// occ has w*h*layers entries; via and returns have w*h entries. 0 is free,
// positive labels are accessible to the matching net, -1 is blocked.
// via must include the complete barrel sweep through *all* physical layers.
// returns is a uint8_t mask: nonzero marks independently qualified transitions.
// Returns path size (start to goal), -1 no path, -2 node budget, -3 output
// capacity, -4 invalid input, -5 insufficient memory. Costs are grid units:
// orthogonal=10, diagonal=14, multiplied by layer_cost[layer].
#ifdef __cplusplus
extern "C" {
#endif
int slow_route(int w,int h,int layers,const int16_t *occ,const int16_t *via,
    const uint8_t *returns,int net,int start,int goal,int allow_via,
    const int *layer_cost,int via_cost,int heuristic_weight,int node_budget,
    int margin,int *path,int capacity);
// Same routing permissions and hard obstacles. Per-cell additive traversal
// cost (uint8 in orthogonal grid cost units), e.g. near a mutable pour edge.
int slow_route_cost(int w,int h,int layers,const int16_t *occ,const int16_t *via,
    const uint8_t *returns,int net,int start,int goal,int allow_via,
    const int *layer_cost,int via_cost,int heuristic_weight,int node_budget,
    int margin,int *path,int capacity,const uint8_t *penalty);

// Same masks and permissions. Any listed free launch may connect to any
// listed free landing of the opposite physical group; path identifies both.
int slow_route_groups(int w,int h,int layers,const int16_t *occ,const int16_t *via,
    const uint8_t *returns,int net,const int *starts,int ns,const int *goals,int ng,
    int allow_via,const int *layer_cost,int via_cost,int weight,int budget,int margin,
    int *path,int capacity,const uint8_t *penalty);
// Expansions charged by the last multilayer call on this thread, including failures.
int slow_last_expanded(void);

// Bidirectional integer Dijkstra for a frozen allowlisted slow-net window.
// ONLY zero is traversable in occ and via (via already includes returns).
// Symmetric step cost: 10/14*layer_cost + ceil((price[a]+price[b])/2).
// A layer change uses via_cost + via_price[xy]. Returns the combined number
// of popped vertices through used (including budget exhaustion).
int slow_wave(int w,int h,int layers,const int16_t* occ,const int16_t* via,
    const uint8_t* price,const uint8_t* via_price,const int* layer_cost,int via_cost,
    const int* starts,int ns,const int* goals,int ng,int budget,int* path,int capacity,int* used);

// Same engine, single-layer physical-length mode. max_steps is measured in
// pitches (diagonal = sqrt(2)). Optional swept-edge callback: 1 accepts,
// 0 rejects, negative aborts. Endpoint callbacks receive (k,k).
// Additional statuses: -6 callback aborted, -7 blocked endpoint.
typedef int (*slow_edge_fn)(int from,int to,void *context);
int slow_window(int w,int h,const int16_t *occ,int start,int goal,int budget,
    double max_steps,slow_edge_fn edge,void *context,int *path,int capacity,int *expanded);

// Paint one polygon at grid centres using even/odd rings (including holes).
// xy is 2*n interleaved coordinates. ends are cumulative vertex counts.
// Overlapping different labels become blocked. Returns 0 on success.
int slow_paint(int16_t *mask,int w,int h,const double *xy,int n,
    const int *ends,int rings,int label);
#ifdef __cplusplus
}
#endif
