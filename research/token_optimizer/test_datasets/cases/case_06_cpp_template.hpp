#ifndef VECTOR_POOL_HPP
#define VECTOR_POOL_HPP

#include <vector>
#include <cstddef>
#include <stdexcept>

template <typename T>
class VectorPool {
public:
    explicit VectorPool(size_t capacity) : m_capacity(capacity) {
        if (capacity == 0) throw std::invalid_argument("Capacity must be non-zero");
        m_items.reserve(capacity);
    }

    void push(const T& item) {
        if (m_items.size() >= m_capacity) throw std::overflow_error("Pool full");
        m_items.push_back(item);
    }

    size_t size() const noexcept { return m_items.size(); }

private:
    size_t m_capacity;
    std::vector<T> m_items;
};

#endif
