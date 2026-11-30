#include <Arduino.h>
#include <MemoryManager.h>

namespace freeink {
MemoryManager& MemoryManager::instance() {
  static MemoryManager manager;
  return manager;
}

int MemoryManager::registerSink(const CacheSink&) { return 0; }
size_t MemoryManager::freeBytes(MemPool) const { return ESP.getFreeHeap(); }
bool MemoryManager::ensureFree(size_t bytes, MemPool pool) { return freeBytes(pool) >= bytes; }
}  // namespace freeink
