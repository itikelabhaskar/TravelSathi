// A crew shift belongs to one service. Station teams can also cover trains on their route.
export function officersFor(trip, staff) {
  if (!trip) return [];
  return staff.filter(person => person.trip_id === trip.id ||
    (trip.mode === "rail" && person.station && trip.stops.includes(person.station)));
}
